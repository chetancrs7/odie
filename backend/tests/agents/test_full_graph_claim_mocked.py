"""Run the whole graph with a claim."""

from datetime import UTC, datetime
from typing import Any

import pytest

from app.agents import llm
from app.agents.graph import run_graph
from app.agents.nodes import quant
from app.agents.state import OdyxState, new_state
from tests.agents.fake_llm import FakeStructuredLLM
from tests.agents.mock_mcp import MockMCPClient, make_related_news
from tests.agents.samples import MATCH_ID
from tests.agents.test_full_graph_mocked_llm import BASELINE, BET, DEEP_PATH, path

CLAIM = "I heard the striker is out"


@pytest.fixture(autouse=True)
def model(monkeypatch: pytest.MonkeyPatch, mcp_client: MockMCPClient) -> FakeStructuredLLM:
    fake = FakeStructuredLLM()
    monkeypatch.setattr(llm, "get_deep_llm", lambda: fake)
    monkeypatch.setattr(llm, "get_quick_llm", lambda: fake)
    monkeypatch.setattr(quant, "_predict", lambda *_: {**BASELINE})
    # Published 30 minutes before the first move
    story = {**make_related_news(1, 0.7), "published_at_iso": "2025-03-15T08:30:00+00:00"}
    mcp_client.related_news = [story]
    return fake


async def run(**fields: Any) -> OdyxState:
    return await run_graph(new_state(MATCH_ID, "1x2_home", **fields))


async def test_claim_reaches_the_report() -> None:
    state = await run(user_claim=CLAIM)

    assert path(state) == [*DEEP_PATH[:4], "claim_analyst", *DEEP_PATH[4:]]
    assert state["errors"] == []
    claim, report = state["claim_analysis"], state["final_report"]
    assert claim is not None and report is not None
    assert (claim["status"], claim["gap_minutes"]) == ("already_priced_in", 30)
    assert "claim_news" in [item["kind"] for item in report["citations"]]

    # The claim does not change the verdict.
    without = (await run())["final_report"]
    assert without is not None
    for name in ("verdict", "confidence", "ev_pct"):
        assert report[name] == without[name]


async def test_order_with_a_bet() -> None:
    state = await run(user_claim=CLAIM, bet_context=BET)
    expected = [*DEEP_PATH[:4], "claim_analyst", "portfolio_risk", *DEEP_PATH[4:]]
    assert path(state) == expected


async def test_without_a_claim() -> None:
    state = await run()
    assert path(state) == DEEP_PATH
    assert state["claim_analysis"] is None


async def test_flat_line_still_checks_the_claim(mcp_client: MockMCPClient) -> None:
    mcp_client.set_prices([2.0, 2.0, 2.0])
    mcp_client.related_news[0]["published_at_iso"] = datetime.now(UTC).isoformat()

    state = await run(user_claim=CLAIM, bet_context=BET)

    assert path(state) == ["load_user_context", "data_hunter", "claim_analyst", "no_signal"]
    claim, report = state["claim_analysis"], state["final_report"]
    assert claim is not None and report is not None
    assert claim["status"] == "not_priced_in"
    assert report["verdict"] == "NO_SIGNAL"
    assert "## About your claim" in report["narrative"]
