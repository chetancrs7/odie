"""The quant model: baseline home, draw and away probabilities for a match.

A model is two JSON files: the XGBoost model and its metadata, which also holds the
calibration parameters. Nothing is pickled, so loading a model cannot run code.
"""

import json
import logging
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import boto3
import numpy as np
import pandas as pd
from botocore.config import Config
from xgboost import Booster, DMatrix

from app.core.config import BACKEND_DIR, get_settings
from app.services.quant_features import (
    CLASS_LABELS,
    FEATURE_NAMES,
    IMPLIED_BASELINE,
    compute_inference_features,
    normalize_probabilities,
)

logger = logging.getLogger(__name__)

MODEL_FILENAME = "quant_v1.json"
METADATA_FILENAME = "quant_v1.meta.json"

OUTCOMES = ("home", "draw", "away")


class QuantModelError(Exception):
    """Raised when a model cannot be loaded, saved or used."""


@dataclass(frozen=True)
class QuantInput:
    """A match to predict."""

    home_team: str
    away_team: str
    # See LEAGUE_CODES in quant_features.py
    league_code: int
    kickoff_iso: str
    # Keys: form_5, goals_for_5, goals_against_5, rest_days. None uses neutral defaults.
    home_form: dict[str, Any] | None
    away_form: dict[str, Any] | None
    # (home, draw, away), preferably raw 1 / odds, so that the bookmaker margin is known
    odds_implied: tuple[float, float, float] | None
    # (home, draw, away) decimal odds, kept for the expected-value step; not a feature
    best_odds: tuple[float, float, float] | None


@dataclass(frozen=True)
class QuantResult:
    """Probabilities for one match."""

    home_prob: float
    draw_prob: float
    away_prob: float
    # The highest of the three probabilities
    confidence: float
    # home | draw | away
    favorite: str
    # True if the probabilities come from the odds, or a constant, instead of the model
    is_fallback: bool
    model_version: str | None
    features_used: dict[str, float]


def apply_calibration(raw: np.ndarray, calibration: Mapping[str, Any]) -> np.ndarray:
    """Calibrate raw class probabilities and scale each row to sum to 1.

    `sigmoid` is Platt scaling, one 1 / (1 + exp(a * p + b)) per class; `none` changes nothing.
    """
    method = calibration["method"]
    if method == "none":
        return raw
    if method != "sigmoid":
        raise QuantModelError(f"unknown calibration method {method!r}")
    parameters = [calibration["classes"][label] for label in CLASS_LABELS]
    slopes = np.array([item["a"] for item in parameters], dtype=float)
    intercepts = np.array([item["b"] for item in parameters], dtype=float)
    calibrated = 1 / (1 + np.exp(slopes * raw + intercepts))
    return np.asarray(calibrated / calibrated.sum(axis=1, keepdims=True))


def create_s3_client() -> Any:
    """Return an S3 client for the configured endpoint that gives up quickly."""
    settings = get_settings()
    return boto3.client(
        "s3",
        endpoint_url=settings.aws_endpoint_url,
        region_name=settings.aws_default_region,
        aws_access_key_id=settings.aws_access_key_id,
        aws_secret_access_key=settings.aws_secret_access_key.get_secret_value(),
        config=Config(connect_timeout=3, read_timeout=10, retries={"max_attempts": 1}),
    )


class QuantModel:
    """Loads a trained model on first use and predicts, falling back to the odds on any error."""

    def __init__(
        self,
        model_path: str | None = None,
        meta_path: str | None = None,
        s3_client: Any = None,
        s3_bucket: str | None = None,
        s3_key: str | None = None,
        s3_meta_key: str | None = None,
    ) -> None:
        """Metadata locations default to the model's, with `.meta.json` as the extension."""
        self._model_path = Path(model_path) if model_path else None
        if meta_path:
            self._meta_path: Path | None = Path(meta_path)
        else:
            self._meta_path = self._model_path and self._model_path.with_suffix(".meta.json")
        self._s3_client = s3_client
        self._s3_bucket = s3_bucket
        self._s3_key = s3_key
        self._s3_meta_key = s3_meta_key or (s3_key and f"{s3_key.removesuffix('.json')}.meta.json")
        self._booster: Booster | None = None
        self._metadata: dict[str, Any] = {}
        self._load_failed = False

    @classmethod
    def load_default(cls) -> "QuantModel":
        """Return the configured model. It is loaded by the first prediction, or by `load()`."""
        settings = get_settings()
        return cls(
            model_path=str(BACKEND_DIR / settings.quant_model_local_path),
            meta_path=str(BACKEND_DIR / settings.quant_model_metadata_local_path),
            s3_client=create_s3_client(),
            s3_bucket=settings.quant_model_s3_bucket,
            s3_key=settings.quant_model_s3_key,
            s3_meta_key=settings.quant_model_metadata_s3_key,
        )

    @classmethod
    def from_booster(cls, booster: Booster, metadata: dict[str, Any]) -> "QuantModel":
        """Wrap a newly trained booster."""
        model = cls()
        model._set_model(booster, metadata)
        return model

    @property
    def metadata(self) -> dict[str, Any]:
        """The metadata of the loaded model, or an empty dict."""
        return self._metadata

    def is_loaded(self) -> bool:
        return self._booster is not None

    def load(self) -> None:
        """Load the local files, or the S3 copy if there is no local model.

        Raises QuantModelError on any failure.
        """
        try:
            if self._model_path and self._meta_path and self._model_path.exists():
                self._load_files(self._model_path, self._meta_path)
            elif self._s3_client and self._s3_bucket and self._s3_key and self._s3_meta_key:
                # Not kept on disk, where it would hide newer uploads.
                with tempfile.TemporaryDirectory() as directory:
                    model_path, meta_path = self.download_from_s3(
                        self._s3_client,
                        self._s3_bucket,
                        self._s3_key,
                        self._s3_meta_key,
                        directory,
                    )
                    self._load_files(Path(model_path), Path(meta_path))
            else:
                raise QuantModelError(f"no model at {self._model_path} and no S3 location")
        except QuantModelError:
            self._load_failed = True
            raise
        except Exception as error:
            self._load_failed = True
            # XGBoost appends a native stack trace after the first line.
            reason = str(error).partition("\n")[0]
            raise QuantModelError(f"could not load the model: {reason}") from error
        self._load_failed = False

    def _load_files(self, model_path: Path, meta_path: Path) -> None:
        metadata = json.loads(meta_path.read_text(encoding="utf-8"))
        booster = Booster()
        booster.load_model(model_path)
        self._set_model(booster, metadata)

    def _set_model(self, booster: Booster, metadata: dict[str, Any]) -> None:
        """Use the model, unless its features or classes differ from what this code expects."""
        expected = list(FEATURE_NAMES)
        if booster.feature_names != expected or metadata["feature_names"] != expected:
            raise QuantModelError("the model was trained on different features")
        if metadata["class_labels"] != list(CLASS_LABELS):
            raise QuantModelError("the model uses a different class order")
        if "calibration" not in metadata or "version" not in metadata:
            raise QuantModelError("the metadata is incomplete")
        self._booster = booster
        self._metadata = metadata

    def predict_proba(self, features: pd.DataFrame, calibrated: bool = True) -> np.ndarray:
        """Return one (home, draw, away) row per match. Raises QuantModelError if not loaded."""
        if self._booster is None:
            raise QuantModelError("the model is not loaded")
        # Trained with multi:softprob, so these already are probabilities; no softmax needed.
        raw = np.asarray(self._booster.predict(DMatrix(features)), dtype=float)
        # They are 32-bit floats, whose sum is slightly off 1.
        raw /= raw.sum(axis=1, keepdims=True)
        return apply_calibration(raw, self._metadata["calibration"]) if calibrated else raw

    def predict(self, q: QuantInput) -> QuantResult:
        """Predict one match. Never raises: any error gives a fallback result.

        A failed load is not repeated on later calls; call `load()` to try again.
        """
        features: dict[str, float] = {}
        try:
            frame = compute_inference_features(
                q.home_team,
                q.away_team,
                q.league_code,
                q.home_form,
                q.away_form,
                q.odds_implied,
                q.kickoff_iso,
            )
            features = {name: float(frame[name].iloc[0]) for name in FEATURE_NAMES}
            if not self.is_loaded():
                if self._load_failed:
                    return _fallback_result(q, features)
                self.load()
            probabilities = self.predict_proba(frame)[0]
            if not np.isfinite(probabilities).all():
                raise QuantModelError("the model returned an invalid probability")
            return _result(probabilities, features, self._metadata["version"])
        except Exception as error:
            logger.warning("Quant model unavailable, using the odds instead: %s", error)
            return _fallback_result(q, features)

    def _serialize(self) -> tuple[bytes, bytes]:
        if self._booster is None:
            raise QuantModelError("the model is not loaded")
        metadata = json.dumps(self._metadata, indent=2) + "\n"
        return bytes(self._booster.save_raw("json")), metadata.encode()

    def save_to_local(self, model_dir: str) -> tuple[str, str]:
        """Write both files to `model_dir` and return their paths."""
        model, metadata = self._serialize()
        directory = Path(model_dir)
        directory.mkdir(parents=True, exist_ok=True)
        model_path = directory / MODEL_FILENAME
        meta_path = directory / METADATA_FILENAME
        model_path.write_bytes(model)
        meta_path.write_bytes(metadata)
        return str(model_path), str(meta_path)

    def upload_to_s3(self, s3_client: Any, bucket: str, key: str, meta_key: str) -> None:
        """Upload both files. Raises botocore errors."""
        model, metadata = self._serialize()
        for object_key, body in ((key, model), (meta_key, metadata)):
            s3_client.put_object(
                Bucket=bucket, Key=object_key, Body=body, ContentType="application/json"
            )

    @staticmethod
    def download_from_s3(
        s3_client: Any, bucket: str, key: str, meta_key: str, dest_dir: str
    ) -> tuple[str, str]:
        """Download both files to `dest_dir` and return their paths. Raises botocore errors."""
        directory = Path(dest_dir)
        directory.mkdir(parents=True, exist_ok=True)
        model_path = directory / MODEL_FILENAME
        meta_path = directory / METADATA_FILENAME
        for object_key, path in ((key, model_path), (meta_key, meta_path)):
            path.write_bytes(s3_client.get_object(Bucket=bucket, Key=object_key)["Body"].read())
        return str(model_path), str(meta_path)


def _result(
    probabilities: np.ndarray, features: dict[str, float], version: str | None
) -> QuantResult:
    home, draw, away = (round(float(value), 4) for value in probabilities)
    return QuantResult(
        home_prob=home,
        draw_prob=draw,
        away_prob=away,
        confidence=max(home, draw, away),
        favorite=OUTCOMES[int(np.argmax([home, draw, away]))],
        is_fallback=version is None,
        model_version=version,
        features_used=features,
    )


def _fallback_result(q: QuantInput, features: dict[str, float]) -> QuantResult:
    """Use the odds, or the long-run averages if the odds are missing or unusable."""
    try:
        implied = normalize_probabilities(q.odds_implied)
    except (TypeError, ValueError):
        implied = None
    baseline = tuple(IMPLIED_BASELINE[outcome] for outcome in OUTCOMES)
    return _result(np.array(implied or baseline), features, version=None)
