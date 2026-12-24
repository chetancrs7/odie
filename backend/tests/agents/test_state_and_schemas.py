"""Tests for the state helpers, the schemas and the prompt files."""

import pytest
from pydantic import ValidationError

from app.agents.prompts import load_prompt, render_prompt
from app.agents.schemas import FinalReport, MovementVerdict, RiskAssessment
from app.agents.state import (
    MARKET_GROUPS,
    OdyxState,
    market_group_of,
    new_state,
    selection_direction,
)


def test_new_state_fills_defaults() -> None:
    state = new_state("some-id", "1x2_home")
    assert state["depth_mode"] == "deep"
    assert state["trace"] == state["errors"] == state["precedents"] == []
    assert state["started_at"].endswith("+00:00")
    assert state["user_id"] is None
    assert state["final_report"] is None
    assert state.keys() == OdyxState.__annotations__.keys()
    # Every run needs lists of its own.
    assert new_state("a", "1x2_home")["trace"] is not new_state("b", "1x2_home")["trace"]


@pytest.mark.parametrize(
    ("selection", "group", "direction"),
    [
        ("1x2_home", "1x2", "home"),
        ("1x2_draw", "1x2", "draw"),
        ("1x2_away", "1x2", "away"),
        ("ou25_over", "ou25", "over"),
        ("ou25_under", "ou25", "under"),
        ("btts_yes", "btts", "yes"),
        ("btts_no", "btts", "no"),
    ],
)
def test_selection_helpers(selection: str, group: str, direction: str) -> None:
    assert selection in MARKET_GROUPS[group]
    assert market_group_of(selection) == group
    assert selection_direction(selection) == direction


def test_market_groups_cover_seven_selections() -> None:
    assert len(MARKET_GROUPS) == 3
    assert sum(len(members) for members in MARKET_GROUPS.values()) == 7
    with pytest.raises(ValueError, match="unknown selection"):
        market_group_of("corners_over")


VERDICT = {"type": "sharp", "direction": "home", "confidence": 0.7, "reasoning": "Steam move."}
RISK = {"recommendation": "WAIT", "confidence": 0.5, "ev_pct": -1.2, "reasoning": "Fair price."}
REPORT = {
    "verdict": "WAIT",
    "confidence": 0.5,
    "ev_pct": -1.2,
    "summary": "Fair price.",
    "narrative": "## What happened",
}


def test_schemas_accept_valid_data() -> None:
    assert MovementVerdict(**VERDICT).citations == []
    assert RiskAssessment(**RISK).risk_notes == []
    assert FinalReport(**REPORT).bull_case == []


@pytest.mark.parametrize(
    ("schema", "data"),
    [
        (MovementVerdict, {**VERDICT, "type": "unknown"}),
        (MovementVerdict, {**VERDICT, "confidence": 1.5}),
        (RiskAssessment, {**RISK, "recommendation": "BET"}),
        (FinalReport, {**REPORT, "confidence": -0.1}),
    ],
)
def test_schemas_reject_invalid_data(schema: type, data: dict) -> None:
    with pytest.raises(ValidationError):
        schema(**data)


def test_long_text_is_shortened_and_the_limit_is_not_sent() -> None:
    verdict = MovementVerdict(**{**VERDICT, "reasoning": "x" * 700})
    assert len(verdict.reasoning) == 600
    assert "maxLength" not in str(MovementVerdict.model_json_schema())


@pytest.mark.parametrize("name", ["quick_verdict", "line_analyst", "risk_manager", "synthesizer"])
def test_prompts(name: str) -> None:
    template = load_prompt(name)
    assert template.startswith("You are ")
    assert template.count("{context}") == 1
    assert "NO_SIGNAL" in template or "no signal" in template
    assert not any(line.startswith("# ") for line in template.splitlines())
    assert render_prompt(name, '{"a": 1}').endswith('{"a": 1}')
