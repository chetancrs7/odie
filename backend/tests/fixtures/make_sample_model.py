"""Rebuild sample_quant_model.json and its metadata from sample_matches.csv.

Usage, from backend/: uv run python -m tests.fixtures.make_sample_model

Needed only when the features or the metadata format change.
"""

import shutil
import tempfile
from pathlib import Path

from scripts import train_quant

FIXTURES = Path(__file__).parent


def main() -> None:
    # Few trees keep the committed file small.
    train_quant.HYPERPARAMS["n_estimators"] = 20
    with tempfile.TemporaryDirectory() as directory:
        shutil.copy(FIXTURES / "sample_matches.csv", Path(directory) / "2324_E0.csv")
        result = train_quant.train_and_save(directory, directory)
        shutil.copy(result.model_path, FIXTURES / "sample_quant_model.json")
        shutil.copy(result.meta_path, FIXTURES / "sample_quant_model.meta.json")


if __name__ == "__main__":
    main()
