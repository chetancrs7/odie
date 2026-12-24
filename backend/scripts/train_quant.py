"""Train the quant model on football-data.co.uk results and odds.

Usage: python -m scripts.train_quant [--data-dir DIR] [--out-dir DIR] [--upload]
                                     [--season-train 2324] [--season-val 2425] [--seed 42]

The first 80% of the training season fits the model. The rest stops the training early and
fits the calibration. The validation season is used for the metrics only.
"""

import argparse
import hashlib
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from botocore.exceptions import BotoCoreError, ClientError
from sklearn.calibration import CalibratedClassifierCV
from sklearn.frozen import FrozenEstimator
from sklearn.metrics import accuracy_score, log_loss, precision_recall_fscore_support
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from xgboost import XGBClassifier

from app.core.config import BACKEND_DIR, get_settings
from app.db.models import TeamForm
from app.db.session import SessionFactory
from app.services.quant_features import (
    CLASS_LABELS,
    FEATURE_NAMES,
    LEAGUE_CODES,
    ODDS_COLUMNS,
    compute_training_features,
    latest_team_form,
)
from app.services.quant_model import QuantModel, create_s3_client
from scripts.download_football_data import DATA_DIR, DIVISIONS

MODEL_DIR = BACKEND_DIR / "data" / "models"
MODEL_VERSION = "1"
DEFAULT_SEASON_TRAIN = "2324"
DEFAULT_SEASON_VAL = "2425"
DEFAULT_SEED = 42

CALIBRATION_SHARE = 0.2
EARLY_STOPPING_ROUNDS = 30
RELIABILITY_BUCKETS = 10
HYPERPARAMS: dict[str, Any] = {
    "objective": "multi:softprob",
    "n_estimators": 300,
    "max_depth": 5,
    "learning_rate": 0.05,
    "subsample": 0.8,
    "colsample_bytree": 0.8,
    "eval_metric": "mlogloss",
}

COLUMN_NAMES = {
    "HomeTeam": "home_team",
    "AwayTeam": "away_team",
    "FTHG": "fthg",
    "FTAG": "ftag",
    "FTR": "ftr",
}


class TrainingError(Exception):
    """Raised when the data cannot be used for training."""


@dataclass(frozen=True)
class TrainingResult:
    model: QuantModel
    model_path: Path
    meta_path: Path
    matches: pd.DataFrame


def load_matches(data_dir: Path) -> tuple[pd.DataFrame, str]:
    """Return every played match, oldest first, and the SHA256 of all the CSV bytes."""
    digest = hashlib.sha256()
    frames = []
    for path in sorted(data_dir.glob("*_*.csv")):
        season, _, division = path.stem.partition("_")
        if division not in DIVISIONS:
            print(f"Ignoring {path.name}: unknown division {division!r}", file=sys.stderr)
            continue
        digest.update(path.read_bytes())
        # Some seasons start with a byte order mark; older files are not always UTF-8.
        raw = pd.read_csv(path, encoding="utf-8-sig", encoding_errors="replace")
        raw = raw.rename(columns=COLUMN_NAMES)
        odds = [name for columns in ODDS_COLUMNS for name in columns if name in raw.columns]
        frame = raw[[*COLUMN_NAMES.values(), *odds]].copy()
        # Some seasons write 16/08/2024, others 16/08/24.
        frame["date"] = pd.to_datetime(raw["Date"], dayfirst=True, format="mixed")
        frame["league_code"] = LEAGUE_CODES[DIVISIONS[division]]
        frame["season"] = season
        frames.append(frame)
    if not frames:
        raise TrainingError(f"no CSV files in {data_dir}; run `make download-data` first")

    matches = pd.concat(frames, ignore_index=True)
    # Fixtures that have not been played yet have no result.
    matches = matches.dropna(subset=["date", *COLUMN_NAMES.values()])
    matches = matches[matches["ftr"].isin(CLASS_LABELS)]
    return matches.sort_values("date", kind="stable", ignore_index=True), digest.hexdigest()


def split_rows(
    matches: pd.DataFrame, season_train: str, season_val: str, seed: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return the row numbers for fitting, for calibration and for validation, in date order.

    Without a validation season, a random 20% of the training season takes its place.
    """
    train = np.flatnonzero(matches["season"] == season_train)
    val = np.flatnonzero(matches["season"] == season_val)
    if len(train) == 0:
        raise TrainingError(f"no matches for the training season {season_train}")
    if len(val) == 0:
        print(f"No matches for season {season_val}: validating on a random 20%", file=sys.stderr)
        shuffled = np.random.default_rng(seed).permutation(train)
        cut = max(round(len(train) * 0.2), 1)
        val, train = np.sort(shuffled[:cut]), np.sort(shuffled[cut:])
    cut = len(train) - max(round(len(train) * CALIBRATION_SHARE), 1)
    return train[:cut], train[cut:], val


def fit_calibration(
    classifier: XGBClassifier, features: pd.DataFrame, labels: pd.Series
) -> dict[str, Any]:
    """Fit Platt scaling per class and return its parameters as plain numbers."""
    if labels.nunique() < len(CLASS_LABELS):
        print("Not calibrated: the calibration matches lack an outcome", file=sys.stderr)
        return {"method": "none"}
    # The classifier is frozen, so nothing is refitted and one split with every row is enough.
    # The default of five folds would fail on small samples.
    rows = np.arange(len(labels))
    calibrated = CalibratedClassifierCV(
        FrozenEstimator(classifier), method="sigmoid", cv=[(rows, rows)], ensemble=False
    )
    calibrated.fit(features, labels)
    (fitted,) = calibrated.calibrated_classifiers_
    return {
        "method": "sigmoid",
        "formula": "1 / (1 + exp(a * p + b)) per class, then scaled to sum to 1",
        "classes": {
            label: {"a": float(sigmoid.a_), "b": float(sigmoid.b_)}
            for label, sigmoid in zip(CLASS_LABELS, fitted.calibrators, strict=True)
        },
    }


def evaluate(labels: pd.Series, probabilities: np.ndarray) -> dict[str, Any]:
    """Return log-loss, multiclass Brier score (0 to 2), accuracy and per-class metrics."""
    classes = list(range(len(CLASS_LABELS)))
    predicted = probabilities.argmax(axis=1)
    outcomes = np.eye(len(classes))[labels.to_numpy()]
    precision, recall, _, support = precision_recall_fscore_support(
        labels, predicted, labels=classes, zero_division=0
    )
    return {
        "log_loss": float(log_loss(labels, probabilities, labels=classes)),
        "brier": float(((probabilities - outcomes) ** 2).sum(axis=1).mean()),
        "accuracy": float(accuracy_score(labels, predicted)),
        "per_class": {
            label: {
                "precision": float(precision[index]),
                "recall": float(recall[index]),
                "support": int(support[index]),
            }
            for index, label in enumerate(CLASS_LABELS)
        },
    }


def reliability_table(labels: pd.Series, probabilities: np.ndarray) -> list[dict[str, Any]]:
    """Compare the favorite's predicted probability with how often it won, in 10 buckets."""
    favorite_prob = probabilities.max(axis=1)
    favorite_won = probabilities.argmax(axis=1) == labels.to_numpy()
    buckets = np.minimum((favorite_prob * RELIABILITY_BUCKETS).astype(int), RELIABILITY_BUCKETS - 1)
    table = []
    for bucket in range(RELIABILITY_BUCKETS):
        rows = buckets == bucket
        table.append(
            {
                "from": bucket / RELIABILITY_BUCKETS,
                "to": (bucket + 1) / RELIABILITY_BUCKETS,
                "count": int(rows.sum()),
                "predicted": float(favorite_prob[rows].mean()) if rows.any() else None,
                "actual": float(favorite_won[rows].mean()) if rows.any() else None,
            }
        )
    return table


def bookmaker_probabilities(features: pd.DataFrame) -> np.ndarray:
    """The odds alone, as a benchmark for the model."""
    return features[["implied_home", "implied_draw", "implied_away"]].to_numpy()


def print_report(
    labels: pd.Series, raw: np.ndarray, calibrated: np.ndarray, bookmaker: np.ndarray
) -> None:
    """Print the metrics, the per-class metrics and the reliability table."""
    print(f"\n{'':<18}{'log-loss':>10}{'Brier':>10}{'accuracy':>10}")
    for name, probabilities in (
        ("model, calibrated", calibrated),
        ("model, raw", raw),
        ("bookmaker odds", bookmaker),
    ):
        scores = evaluate(labels, probabilities)
        print(
            f"{name:<18}{scores['log_loss']:>10.4f}{scores['brier']:>10.4f}"
            f"{scores['accuracy']:>10.4f}"
        )

    print(f"\n{'class':<18}{'precision':>10}{'recall':>10}{'matches':>10}")
    for label, scores in evaluate(labels, calibrated)["per_class"].items():
        print(
            f"{label:<18}{scores['precision']:>10.4f}{scores['recall']:>10.4f}"
            f"{scores['support']:>10}"
        )

    print("\nCalibration of the favorite")
    print(f"{'probability':<18}{'predicted':>10}{'actual':>10}{'matches':>10}")
    for row in reliability_table(labels, calibrated):
        interval = f"{row['from']:.1f}-{row['to']:.1f}"
        predicted, actual = (
            "-" if row[name] is None else f"{row[name]:.4f}" for name in ("predicted", "actual")
        )
        print(f"{interval:<18}{predicted:>10}{actual:>10}{row['count']:>10}")


def train_and_save(
    data_dir: str | Path,
    out_dir: str | Path,
    seed: int = DEFAULT_SEED,
    season_train: str = DEFAULT_SEASON_TRAIN,
    season_val: str = DEFAULT_SEASON_VAL,
) -> TrainingResult:
    """Train, calibrate and evaluate a model, print a report and write both files.

    Touches neither S3 nor the database. Raises TrainingError if the data is unusable.
    """
    matches, data_hash = load_matches(Path(data_dir))
    features, labels = compute_training_features(matches)
    fit, calibration_rows, val = split_rows(matches, season_train, season_val, seed)
    if labels.iloc[fit].nunique() < len(CLASS_LABELS):
        raise TrainingError("the training matches need at least one home win, draw and away win")

    classifier = XGBClassifier(
        **HYPERPARAMS, random_state=seed, early_stopping_rounds=EARLY_STOPPING_ROUNDS
    )
    held_out = (features.iloc[calibration_rows], labels.iloc[calibration_rows])
    classifier.fit(features.iloc[fit], labels.iloc[fit], eval_set=[held_out], verbose=False)
    calibration = fit_calibration(classifier, *held_out)
    # A saved booster would predict with every tree, including those after the best round.
    booster = classifier.get_booster()[: classifier.best_iteration + 1]

    metadata: dict[str, Any] = {
        "version": MODEL_VERSION,
        "trained_at_iso": datetime.now(UTC).isoformat(timespec="seconds"),
        "data_hash": data_hash,
        "hyperparams": {
            **HYPERPARAMS,
            "num_class": len(CLASS_LABELS),
            "random_state": seed,
            "early_stopping_rounds": EARLY_STOPPING_ROUNDS,
            "best_iteration": int(classifier.best_iteration),
        },
        "feature_names": list(FEATURE_NAMES),
        "feature_order": {name: index for index, name in enumerate(FEATURE_NAMES)},
        "class_labels": list(CLASS_LABELS),
        "calibration": calibration,
    }
    model = QuantModel.from_booster(booster, metadata)

    # Evaluate the model as it will be served, not the scikit-learn wrapper.
    val_features, val_labels = features.iloc[val], labels.iloc[val]
    raw = model.predict_proba(val_features, calibrated=False)
    calibrated = model.predict_proba(val_features)
    bookmaker = bookmaker_probabilities(val_features)
    metadata["metrics"] = {
        # The top-level scores describe the calibrated output, which is what predict() returns.
        **evaluate(val_labels, calibrated),
        "raw": evaluate(val_labels, raw),
        "bookmaker": evaluate(val_labels, bookmaker),
        "reliability": reliability_table(val_labels, calibrated),
        "n_train": len(fit),
        "n_calibration": len(calibration_rows),
        "n_val": len(val),
    }
    model_path, meta_path = model.save_to_local(str(out_dir))

    print(f"Trained on {len(fit)} matches, calibrated on {len(calibration_rows)}")
    print(f"Validated on {len(val)} matches")
    print_report(val_labels, raw, calibrated, bookmaker)
    return TrainingResult(model, Path(model_path), Path(meta_path), matches)


def upsert_team_form(session: Session, matches: pd.DataFrame) -> int:
    """Write each team's current form to Postgres, commit and return the number of teams."""
    rows = [
        {
            "team_name": row["team"],
            "league_code": row["league_code"],
            "last_5_points_avg": round(row["form_5"], 3),
            "goals_for_5_avg": round(row["goals_for_5"], 3),
            "goals_against_5_avg": round(row["goals_against_5"], 3),
            "rest_days": row["rest_days"],
        }
        for row in latest_team_form(matches).to_dict("records")
    ]
    statement = insert(TeamForm).values(rows)
    updates = {name: statement.excluded[name] for name in rows[0] if name != "team_name"}
    session.execute(
        statement.on_conflict_do_update(
            index_elements=["team_name"], set_={**updates, "updated_at": func.now()}
        )
    )
    session.commit()
    return len(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description="Train the quant model.")
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR, help="folder with the CSVs")
    parser.add_argument("--out-dir", type=Path, default=MODEL_DIR, help="folder for the model")
    parser.add_argument("--upload", action="store_true", help="also upload the model to S3")
    parser.add_argument("--season-train", default=DEFAULT_SEASON_TRAIN, help="e.g. 2324")
    parser.add_argument("--season-val", default=DEFAULT_SEASON_VAL, help="e.g. 2425")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args()

    try:
        result = train_and_save(
            args.data_dir, args.out_dir, args.seed, args.season_train, args.season_val
        )
    except TrainingError as error:
        print(f"Cannot train: {error}", file=sys.stderr)
        return 1

    try:
        with SessionFactory() as session:
            team_form = f"{upsert_team_form(session, result.matches)} teams"
    except SQLAlchemyError as error:
        team_form = "skipped"
        print(f"\nWARNING: team_form not updated ({type(error).__name__}).", file=sys.stderr)
        print("Is Postgres running, and has `make db-migrate` been run?", file=sys.stderr)

    uploaded = "no"
    if args.upload:
        settings = get_settings()
        try:
            result.model.upload_to_s3(
                create_s3_client(),
                settings.quant_model_s3_bucket,
                settings.quant_model_s3_key,
                settings.quant_model_metadata_s3_key,
            )
            uploaded = f"yes, s3://{settings.quant_model_s3_bucket}/{settings.quant_model_s3_key}"
        except (BotoCoreError, ClientError) as error:
            print(f"\nUpload failed ({type(error).__name__}).", file=sys.stderr)
            print("Is LocalStack running, and has `make tf-apply` been run?", file=sys.stderr)

    print()
    for name, path in (("model", result.model_path), ("metadata", result.meta_path)):
        print(f"{name:<10} {path} ({path.stat().st_size / 1024:.0f} KB)")
    print(f"{'team_form':<10} {team_form}")
    print(f"{'uploaded':<10} {uploaded}")
    return 1 if args.upload and uploaded == "no" else 0


if __name__ == "__main__":
    sys.exit(main())
