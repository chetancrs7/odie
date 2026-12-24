"""Run the whole graph with a fake LLM and without a database."""

from typing import Any

import pytest

from app.agents import llm
from app.agents.graph import run_graph
from app.agents.nodes import quant
from app.agents.nodes.synthesizer import DISCLAIMER
from app.agents.schemas import FinalReport, MovementVerdict
from app.agents.state import OdyxState, new_state
from app.mcp_server.client import set_mcp_client_for_testing
from tests.agents.fake_llm import CANNED, FakeRawLLM, FakeStructuredLLM
from tests.agents.mock_mcp import MockMCPClient
from tests.agents.samples import MATCH_ID

DEEP_PATH = [
    "load_user_context",
    "data_hunter",
    "quant",
    "line_analyst",
    "risk_manager",
    "synthesizer",
]
BET = {"selection": "1x2_home", "user_odds": 1.9, "stake": 10}

# The fixture's best current price is 1.90, so this probability gives +4.5%.
BASELINE = {
    "home_prob": 0.55,
    "draw_prob": 0.25,
    "away_prob": 0.20,
    "selection_prob": 0.55,
    "favorite": "home",
    "is_fallback": False,
    "model_version": "1",
}


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch, mcp_client: MockMCPClient) -> FakeStructuredLLM:
    """Replace the LLMs, the MCP client and the quant model."""
    model = FakeStructuredLLM()
    use_llm(monkeypatch, model)
    # The compiled graph holds the original function, so replace what it calls.
    monkeypatch.setattr(quant, "_predict", lambda *_: {**BASELINE})
    return model


def use_llm(monkeypatch: pytest.MonkeyPatch, model: Any) -> None:
    monkeypatch.setattr(llm, "get_deep_llm", lambda: model)
    monkeypatch.setattr(llm, "get_quick_llm", lambda: model)


def path(state: OdyxState) -> list[str]:
    return [entry["node"] for entry in state["trace"]]


async def test_deep_path(fake: FakeStructuredLLM) -> None:
    state = await run_graph(new_state(MATCH_ID, "1x2_home"))
    assert path(state) == DEEP_PATH
    assert state["errors"] == []
    assert {entry["status"] for entry in state["trace"]} == {"ok"}

    report = state["final_report"]
    assert report is not None
    # Computed: 0.55 * 1.90 - 1, and 0.6 * 0.8 + 0.4 * 4.5 / 5. The LLM said NO_SIGNAL and 99%.
    assert (report["verdict"], report["ev_pct"], report["confidence"]) == ("VALUE", 4.5, 0.84)
    assert report["narrative"].endswith(DISCLAIMER)
    # The LLM cited a story that does not exist and invented a citation.
    assert [item["title"] for item in report["citations"]] == ["Chelsea striker ruled out"]
    assert state["movement_analysis"] is not None
    assert state["movement_analysis"]["citations"] == ["news:0"]


async def test_prompts_contain_the_data(fake: FakeStructuredLLM) -> None:
    await run_graph(new_state(MATCH_ID, "1x2_home"))
    analyst, risk, writer = fake.prompts
    for text in ("Arsenal vs Chelsea", "| Pinnacle | 1.950 |", "news:0 | BBC Sport", "0.55"):
        assert text in analyst
    assert "precedent:0 | Sharp move" in analyst
    assert '"recommended_decision": "VALUE"' in risk
    assert '"recommendation": "VALUE"' in writer
    assert not any("{context}" in prompt for prompt in fake.prompts)


async def test_quick_path(fake: FakeStructuredLLM) -> None:
    state = await run_graph(new_state(MATCH_ID, "1x2_home", depth_mode="quick"))
    assert path(state) == ["load_user_context", "data_hunter", "quick_verdict"]
    assert state["quant_baseline"] is None
    report = state["final_report"]
    assert report is not None
    assert "deep analysis" in report["quick_mode_note"]
    assert report["bull_case"] == report["citations"] == []
    # At the market's own probability, the margin makes every bet slightly negative.
    assert -10 < report["ev_pct"] < 0


async def test_quick_path_never_calls_a_losing_price_value(
    fake: FakeStructuredLLM, monkeypatch: pytest.MonkeyPatch
) -> None:
    eager = CANNED[FinalReport].model_copy(update={"verdict": "VALUE"})
    use_llm(monkeypatch, FakeStructuredLLM({FinalReport: eager}))
    state = await run_graph(new_state(MATCH_ID, "1x2_home", depth_mode="quick"))
    assert state["final_report"] is not None
    assert state["final_report"]["verdict"] == "WAIT"


@pytest.mark.parametrize("prices", [[2.0], [2.01, 2.0, 2.0]])
async def test_no_signal_path(
    fake: FakeStructuredLLM, mcp_client: MockMCPClient, prices: list[float]
) -> None:
    mcp_client.set_prices(prices)
    state = await run_graph(new_state(MATCH_ID, "1x2_home"))
    assert path(state) == ["load_user_context", "data_hunter", "no_signal"]
    assert state["final_report"] is not None
    assert state["final_report"]["verdict"] == "NO_SIGNAL"
    assert fake.prompts == []


async def test_failed_query_ends_in_no_signal(
    fake: FakeStructuredLLM, mcp_client: MockMCPClient
) -> None:
    mcp_client.raise_on = {"get_match_info": RuntimeError("match not found")}
    state = await run_graph(new_state(MATCH_ID, "1x2_home"))
    assert path(state) == ["load_user_context", "data_hunter", "no_signal"]
    assert state["errors"] == ["data_hunter: RuntimeError: match not found"]
    assert state["final_report"] is not None
    assert state["final_report"]["summary"] == "Upstream error."


async def test_no_mcp_client_routes_to_no_signal(fake: FakeStructuredLLM) -> None:
    set_mcp_client_for_testing(None)
    state = await run_graph(new_state(MATCH_ID, "1x2_home"))
    assert path(state) == ["load_user_context", "data_hunter", "no_signal"]
    assert state["final_report"] is not None
    assert state["final_report"]["verdict"] == "NO_SIGNAL"
    assert "MCP client not initialized" in state["errors"][0]


async def test_quick_path_searches_no_precedents(
    fake: FakeStructuredLLM, mcp_client: MockMCPClient
) -> None:
    await run_graph(new_state(MATCH_ID, "1x2_home", depth_mode="quick"))
    assert mcp_client.calls_to("search_precedents") == []


async def test_llm_that_cannot_be_created(
    fake: FakeStructuredLLM, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail() -> None:
        raise llm.LLMConfigError("GROQ_API_KEY is not set")

    monkeypatch.setattr(llm, "get_deep_llm", fail)
    monkeypatch.setattr(llm, "get_quick_llm", fail)
    state = await run_graph(new_state(MATCH_ID, "1x2_home"))
    assert path(state) == DEEP_PATH
    assert len(state["errors"]) == 3
    assert state["risk_assessment"] is not None
    assert "LLM unavailable" in state["risk_assessment"]["reasoning"]
    assert state["final_report"] is not None
    assert state["final_report"]["verdict"] == "NO_SIGNAL"

    quick = await run_graph(new_state(MATCH_ID, "1x2_home", depth_mode="quick"))
    assert quick["final_report"] is not None
    assert quick["final_report"]["summary"] == "LLM unavailable"
    assert len(quick["errors"]) == 1


@pytest.mark.parametrize("answer", [TimeoutError("too slow"), None, "just text"])
async def test_llm_that_answers_badly(
    fake: FakeStructuredLLM, monkeypatch: pytest.MonkeyPatch, answer: Any
) -> None:
    use_llm(monkeypatch, FakeRawLLM(answer))
    state = await run_graph(new_state(MATCH_ID, "1x2_home"))
    assert path(state) == DEEP_PATH
    assert len(state["errors"]) == 3
    assert state["final_report"] is not None


@pytest.mark.parametrize(
    ("claim", "bet", "extra"),
    [
        ("I heard striker out", None, ["claim_analyst"]),
        (None, BET, ["portfolio_risk"]),
        ("I heard striker out", BET, ["claim_analyst", "portfolio_risk"]),
    ],
)
async def test_personalization_stubs(
    fake: FakeStructuredLLM, claim: str | None, bet: dict[str, Any] | None, extra: list[str]
) -> None:
    state = await run_graph(new_state(MATCH_ID, "1x2_home", user_claim=claim, bet_context=bet))
    assert path(state) == [*DEEP_PATH[:4], *extra, *DEEP_PATH[4:]]
    if claim:
        assert state["claim_analysis"] is not None
        assert state["claim_analysis"]["status"] == "not_implemented"
    if bet:
        assert state["portfolio_assessment"] is not None
        assert state["portfolio_assessment"]["status"] == "not_implemented"


async def test_trap_is_reported_as_pass(
    fake: FakeStructuredLLM, monkeypatch: pytest.MonkeyPatch
) -> None:
    trap = CANNED[MovementVerdict].model_copy(update={"type": "trap", "confidence": 0.9})
    use_llm(monkeypatch, FakeStructuredLLM({MovementVerdict: trap}))
    state = await run_graph(new_state(MATCH_ID, "1x2_home"))
    assert state["final_report"] is not None
    assert state["final_report"]["verdict"] == "TRAP_PASS"
