"""Evaluate a saved quant model on one season. Changes nothing.

Usage: python -m scripts.eval_quant [--model FILE] [--meta FILE] [--data-dir DIR] [--season 2425]
"""

import argparse
import sys
from pathlib import Path

from app.services.quant_features import compute_training_features
from app.services.quant_model import (
    METADATA_FILENAME,
    MODEL_FILENAME,
    QuantModel,
    QuantModelError,
)
from scripts.download_football_data import DATA_DIR
from scripts.train_quant import (
    DEFAULT_SEASON_VAL,
    MODEL_DIR,
    TrainingError,
    bookmaker_probabilities,
    load_matches,
    print_report,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate the quant model.")
    parser.add_argument("--model", type=Path, default=MODEL_DIR / MODEL_FILENAME)
    parser.add_argument("--meta", type=Path, default=MODEL_DIR / METADATA_FILENAME)
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR, help="folder with the CSVs")
    parser.add_argument("--season", default=DEFAULT_SEASON_VAL, help="e.g. 2425")
    args = parser.parse_args()

    model = QuantModel(str(args.model), str(args.meta))
    try:
        # predict() would hide a broken model behind the fallback, so load it explicitly.
        model.load()
        matches, _ = load_matches(args.data_dir)
    except (QuantModelError, TrainingError) as error:
        print(f"Cannot evaluate: {error}", file=sys.stderr)
        return 1

    features, labels = compute_training_features(matches)
    rows = matches["season"] == args.season
    if not rows.any():
        print(f"Cannot evaluate: no matches for season {args.season}", file=sys.stderr)
        return 1
    features, labels = features[rows], labels[rows]

    metadata = model.metadata
    print(f"Model version {metadata['version']}, trained {metadata['trained_at_iso']}")
    print(f"Season {args.season}, {len(labels)} matches")
    print_report(
        labels,
        raw=model.predict_proba(features, calibrated=False),
        calibrated=model.predict_proba(features),
        bookmaker=bookmaker_probabilities(features),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
