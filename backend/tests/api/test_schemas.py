"""Tests for the validation of analysis requests."""

from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.agents.state import MARKET_GROUPS
from app.api.v1.schemas import SELECTIONS, AnalyzeRequest


def build(**fields: Any) -> AnalyzeRequest:
    return AnalyzeRequest.model_validate(
        {"match_id": str(uuid4()), "selection": "1x2_home", **fields}
    )


def test_defaults() -> None:
    request = build(bet_context={"user_odds": 1.9})

    assert request.depth_mode == "deep"
    assert request.user_claim is None
    assert request.bet_context is not None
    assert request.bet_context.bet_type == "single"


def test_selections_are_the_markets_of_the_graph() -> None:
    assert list(SELECTIONS) == [name for group in MARKET_GROUPS.values() for name in group]


@pytest.mark.parametrize(
    "fields",
    [
        {"selection": "home"},
        {"match_id": "1"},
        {"depth_mode": "slow"},
        {"user_claim": "x" * 501},
        {"user_claim": "striker out", "depth_mode": "quick"},
        {"bet_context": {}},
        {"bet_context": {"user_odds": 1.9}, "depth_mode": "quick"},
        {"bet_context": {"user_odds": 1.0}},
        {"bet_context": {"user_odds": 1000}},
        {"bet_context": {"user_odds": 2, "stake": 0}},
        {"bet_context": {"user_odds": 2, "bet_type": "system"}},
        {"bet_context": {"user_odds": 2, "legs": [{}] * 6}},
        {"bet_context": {"user_odds": 2, "legs": [{"odds": float("nan")}]}},
        {"bet_context": {"user_odds": 2, "legs": [{"team": "a\x00"}]}},
        {"bet_context": {"user_odds": 2, "legs": [{"team": "a" * 5000}]}},
    ],
    ids=lambda fields: str(fields)[:60],
)
def test_invalid_requests(fields: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        build(**fields)
