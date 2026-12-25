"""Run the whole graph with a bet."""

from typing import Any

import pytest

from app.agents import llm
from app.agents.graph import run_graph
from app.agents.nodes import load_user_context, quant
from app.agents.state import new_state
from tests.agents.fake_llm import FakeStructuredLLM
from tests.agents.mock_mcp import MockMCPClient
from tests.agents.samples import MATCH_ID
from tests.agents.test_full_graph_mocked_llm import BASELINE

PROFILE = {"risk_appetite": "conservative", "bankroll_band": "small", "max_exposure_pct": 0.02}


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch, mcp_client: MockMCPClient) -> FakeStructuredLLM:
    fake = FakeStructuredLLM()
    monkeypatch.setattr(llm, "get_deep_llm", lambda: fake)
    monkeypatch.setattr(quant, "_predict", lambda *_: {**BASELINE})
    monkeypatch.setattr(load_user_context, "_fetch_profile", lambda user_id: PROFILE)
    return fake


@pytest.mark.parametrize(
    ("legs", "status", "ev_pct", "verdict"),
    [
        (None, "ok", 4.5, "VALUE"),
        ([{"selection": "btts_yes"}], "multi_partial", None, "VALUE"),
        ([{"selection": "1x2_away"}], "multi_partial", None, "TRAP_PASS"),
    ],
    ids=["single", "correlated", "exclusive"],
)
async def test_bet_flows_through_the_graph(
    model: FakeStructuredLLM,
    legs: list[dict[str, Any]] | None,
    status: str,
    ev_pct: float | None,
    verdict: str,
) -> None:
    bet = {
        "selection": "1x2_home",
        "user_odds": 1.90,
        "stake": 10,
        "bet_type": "multi" if legs else "single",
        "legs": legs,
    }
    state = await run_graph(new_state(MATCH_ID, "1x2_home", user_id="user-1", bet_context=bet))

    assert state["errors"] == []
    [entry] = [entry for entry in state["trace"] if entry["node"] == "portfolio_risk"]
    assert f"status={status}" in entry["summary"]
    portfolio, report = state["portfolio_assessment"], state["final_report"]
    assert portfolio is not None and report is not None
    assert (portfolio["status"], portfolio["ev_pct"]) == (status, ev_pct)
    assert portfolio["appetite"] == "conservative"
    # The single bet and the leg at the best price, 1.90, are worth the same here.
    assert (report["verdict"], report["ev_pct"]) == (verdict, 4.5)
    assert "### portfolio_assessment" in model.prompts[-1]
