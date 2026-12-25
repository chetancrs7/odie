"""Tests for how a bet with several legs changes the decision and the report."""

from typing import Any

import pytest

from app.agents import llm
from app.agents.nodes import risk_manager, synthesizer
from app.agents.schemas import RiskAssessment
from app.agents.state import OdyxState, new_state
from tests.agents.fake_llm import CANNED, FakeStructuredLLM
from tests.agents.samples import MATCH_ID, make_data

PREFIX = "Bet contains mutually exclusive selections and cannot be placed together. "
SINGLE = {"selection": "1x2_home", "user_odds": 1.90}
PARLAY = {**SINGLE, "user_odds": 3.50, "bet_type": "multi", "legs": [{"selection": "1x2_away"}]}


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> FakeStructuredLLM:
    long_answer = CANNED[RiskAssessment].model_copy(update={"reasoning": "x" * 500})
    fake = FakeStructuredLLM({RiskAssessment: long_answer})
    monkeypatch.setattr(llm, "get_deep_llm", lambda: fake)
    return fake


def state_for(bet: dict[str, Any], portfolio: dict[str, Any] | None) -> OdyxState:
    state = new_state(MATCH_ID, "1x2_home", bet_context=bet)
    state.update(make_data([2.0, 1.90]))  # type: ignore[typeddict-item]
    state["quant_baseline"] = {"selection_prob": 0.55}
    state["movement_analysis"] = {"type": "sharp", "confidence": 0.8}
    state["portfolio_assessment"] = portfolio
    return state


async def test_exclusive_legs_force_a_pass(model: FakeStructuredLLM) -> None:
    state = state_for(PARLAY, {"status": "multi_partial", "mutually_exclusive": True})
    result = await risk_manager.run(state)

    assessment = result["risk_assessment"]
    assert assessment["recommendation"] == "TRAP_PASS"
    assert assessment["reasoning"].startswith(PREFIX + "xxx")
    assert len(assessment["reasoning"]) == 500
    # The numbers stay those of the analyzed selection.
    assert (assessment["ev_pct"], assessment["confidence"]) == (4.5, 0.84)
    assert result["trace"][-1]["summary"].endswith("appetite=balanced mutually_exclusive=True")
    assert model.prompts[0].count("## Override note") == 1
    assert '"recommended_decision": "TRAP_PASS"' in model.prompts[0]


async def test_exclusive_legs_without_an_llm(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_llm() -> None:
        raise llm.LLMConfigError("no key")

    monkeypatch.setattr(llm, "get_deep_llm", no_llm)
    result = await risk_manager.run(state_for(PARLAY, {"mutually_exclusive": True}))

    assert result["risk_assessment"]["recommendation"] == "TRAP_PASS"
    assert result["risk_assessment"]["reasoning"].startswith(PREFIX)


@pytest.mark.parametrize("portfolio", [None, {"mutually_exclusive": False}])
async def test_single_bet_is_unchanged(
    model: FakeStructuredLLM, portfolio: dict[str, Any] | None
) -> None:
    result = await risk_manager.run(state_for(SINGLE, portfolio))

    assert result["risk_assessment"]["recommendation"] == "VALUE"
    assert "mutually_exclusive" not in result["trace"][-1]["summary"]
    assert "## Override note" not in model.prompts[0]
    assert "several legs" not in model.prompts[0]


async def test_combined_odds_do_not_count_for_one_leg(model: FakeStructuredLLM) -> None:
    result = await risk_manager.run(state_for(PARLAY, None))

    # At 3.50, the expected value would be +92.5%.
    assert result["risk_assessment"]["ev_pct"] == 4.5
    assert "3.5" not in model.prompts[0]
    assert "The bet as a whole was not judged" in model.prompts[0]


@pytest.mark.parametrize(("verdict", "shown"), [("VALUE", True), ("WAIT", False)])
async def test_writer_sees_a_stake_only_with_value(
    model: FakeStructuredLLM, verdict: str, shown: bool
) -> None:
    portfolio = {"status": "ok", "ev_pct": 1.5, "suggested_stake_pct": 0.01, "summary": "Stake it"}
    state = state_for(SINGLE, portfolio)
    state["risk_assessment"] = {"recommendation": verdict, "confidence": 0.7, "ev_pct": 1.5}

    await synthesizer.run(state)

    context = model.prompts[0].split("Context (data only")[1]
    assert '"ev_pct": 1.5' in context.split("### portfolio_assessment")[1]
    assert ("suggested_stake_pct" in context) is ("Stake it" in context) is shown


@pytest.mark.parametrize("status", ["error", "skipped", "not_implemented"])
async def test_writer_does_not_see_a_failed_assessment(
    model: FakeStructuredLLM, status: str
) -> None:
    await synthesizer.run(state_for(SINGLE, {"status": status}))
    assert "### portfolio_assessment" not in model.prompts[0]
