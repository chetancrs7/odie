"""The scenarios of the offline evals: their format, loading and validation."""

import json
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from app.core.config import BACKEND_DIR, get_settings

# The fields that `expected` must and may have, per category. A misspelled field would
# otherwise compare nothing, and the scenario would always pass.
EXPECTED_FIELDS: dict[str, tuple[set[str], set[str]]] = {
    "verdict": ({"recommendation"}, {"appetite", "ev_pct"}),
    "appetite": ({"recommendation_by_appetite"}, set()),
    "bet_slip": (
        {"status"},
        {"ev_pct", "kelly_fraction", "mutually_exclusive", "over_exposure", "value_lost_pct"},
    ),
    "claim": ({"claim_status"}, {"gap_minutes", "move_pct"}),
    "guardrails": ({"allowed"}, {"categories_include"}),
    "routing": ({"route_fn", "next_node"}, set()),
    "correlation": ({"flag_count"}, {"has_mutually_exclusive", "relations"}),
    "kelly": ({"kelly_fraction_raw", "kelly_fraction", "suggested_stake_pct"}, set()),
}
CATEGORIES = set(EXPECTED_FIELDS)


class EvalScenario(BaseModel):
    id: str
    description: str
    category: str = Field(description="One of CATEGORIES")
    # Say why in the description.
    skip: bool = False
    input: dict[str, Any]
    expected: dict[str, Any]


def load_dataset(path: str | Path) -> list[EvalScenario]:
    """Load and validate a dataset. Raises ValueError if its content is wrong."""
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"{path} is not valid JSON: {error}") from error
    if not isinstance(raw, list):
        raise ValueError(f"{path} must contain a list of scenarios")
    scenarios = []
    for number, item in enumerate(raw, start=1):
        try:
            scenarios.append(EvalScenario.model_validate(item))
        except ValidationError as error:
            raise ValueError(f"scenario {number} in {path} is invalid: {error}") from error
    validate_dataset(scenarios)
    return scenarios


def validate_dataset(scenarios: list[EvalScenario]) -> None:
    """Raise ValueError with the first problem found."""
    seen: set[str] = set()
    for scenario in scenarios:
        name = scenario.id
        if not re.fullmatch(r"[a-z][a-z0-9_]*", name):
            raise ValueError(f"id {name!r} is not snake_case")
        if name in seen:
            raise ValueError(f"duplicate id {name!r}")
        seen.add(name)
        if scenario.category not in CATEGORIES:
            raise ValueError(f"{name}: unknown category {scenario.category!r}")
        if not scenario.description.strip():
            raise ValueError(f"{name}: empty description")
        if not scenario.expected:
            raise ValueError(f"{name}: empty expected")
        required, optional = EXPECTED_FIELDS[scenario.category]
        if missing := required - scenario.expected.keys():
            raise ValueError(f"{name}: expected lacks {sorted(missing)}")
        if unknown := scenario.expected.keys() - required - optional:
            raise ValueError(f"{name}: expected has unknown fields {sorted(unknown)}")


def default_dataset_path() -> Path:
    return BACKEND_DIR / get_settings().eval_dataset_path


def default_baseline_path() -> Path:
    return BACKEND_DIR / get_settings().eval_baseline_path
