"""Fixtures for the evals. Nothing here needs a database, the MCP server or an LLM."""

from pathlib import Path

import pytest

from app.agents.evals.dataset import EvalScenario, load_dataset

DATASET_PATH = Path(__file__).resolve().parents[2] / "evals" / "full_eval_dataset.json"


def load_committed() -> list[EvalScenario]:
    """Load the committed dataset. Also used where fixtures are not available."""
    if not DATASET_PATH.exists():
        pytest.fail(
            "evals/full_eval_dataset.json missing from repo — regenerate with "
            "make build-eval-dataset",
            pytrace=False,
        )
    return load_dataset(DATASET_PATH)


def non_skipped(scenarios: list[EvalScenario]) -> list[EvalScenario]:
    return [scenario for scenario in scenarios if not scenario.skip]


@pytest.fixture(scope="session")
def scenarios() -> list[EvalScenario]:
    return load_committed()
