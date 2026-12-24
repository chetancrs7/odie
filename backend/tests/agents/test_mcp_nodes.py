"""Tests for the nodes that read their data through MCP."""

from collections.abc import Callable
from typing import Any

import pytest

from app.agents import llm
from app.agents.nodes import data_hunter, line_analyst, quant
from app.agents.schemas import MovementVerdict
from app.agents.state import OdyxState, new_state
from app.services.quant_model import QuantInput, QuantModel, QuantResult
from tests.agents.fake_llm import CANNED, FakeStructuredLLM
from tests.agents.mock_mcp import MockMCPClient, make_precedent
from tests.agents.samples import MATCH_ID, MATCH_INFO, make_data


def loaded_state() -> OdyxState:
    """Return the state after data_hunter."""
    state = new_state(MATCH_ID, "1x2_home")
    state.update(make_data([2.0, 1.95, 1.9]))  # type: ignore[typeddict-item]
    return state


async def test_data_hunter_uses_mcp(mcp_client: MockMCPClient) -> None:
    result = await data_hunter.run(new_state(MATCH_ID, "1x2_home"))
    assert result["match_info"] == MATCH_INFO
    assert len(result["odds_history"]) == 3
    assert len(result["news_items"]) == 2
    assert "errors" not in result
    assert len(result["trace"]) == 1
    assert result["trace"][0]["summary"] == "3 ticks, 2 news items, movement 5.3%"
    # The tools' default of 50 would cut off the opening prices of a busy match.
    (history,) = mcp_client.calls_to("get_odds_history")
    (context,) = mcp_client.calls_to("get_market_context_ticks")
    assert history["market"] == "1x2_home"
    assert context["market_group"] == "1x2"
    assert history["limit"] == context["limit"] == data_hunter.MAX_TICKS


@pytest.mark.parametrize(
    ("tool", "error"),
    [
        ("get_match_info", RuntimeError("connection closed")),
        ("get_match_info", ValueError("match not found")),
        # Data that was already loaded is dropped too.
        ("get_team_news", RuntimeError("connection closed")),
    ],
)
async def test_data_hunter_handles_mcp_error(
    mcp_client: MockMCPClient, tool: str, error: Exception
) -> None:
    mcp_client.raise_on = {tool: error}
    result = await data_hunter.run(new_state(MATCH_ID, "1x2_home"))
    assert result["match_info"] is None
    assert result["odds_history"] == []
    assert result["errors"] == [f"data_hunter: {type(error).__name__}: {error}"]
    assert result["trace"][0]["status"] == "error"


async def test_data_hunter_without_client() -> None:
    result = await data_hunter.run(new_state(MATCH_ID, "1x2_home"))
    assert "MCP client not initialized" in result["errors"][0]


class FakeModel:
    """Records its inputs."""

    def __init__(self) -> None:
        self.inputs: list[QuantInput] = []

    def predict(self, q: QuantInput) -> QuantResult:
        self.inputs.append(q)
        return QuantResult(0.5, 0.3, 0.2, 0.5, "home", False, "1", {})


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> Any:
    fake = FakeModel()
    monkeypatch.setattr(QuantModel, "load_default", lambda: fake)
    quant._get_model.cache_clear()
    yield fake
    quant._get_model.cache_clear()


async def test_quant_uses_mcp_for_team_form(mcp_client: MockMCPClient, model: FakeModel) -> None:
    result = await quant.run(loaded_state())
    assert result["quant_baseline"]["selection_prob"] == 0.5
    assert "form for 2/2 teams" in result["trace"][0]["summary"]
    assert mcp_client.calls_to("get_team_form") == [
        {"team_name": "Arsenal", "league_code": 0},
        {"team_name": "Chelsea", "league_code": 0},
    ]
    (q,) = model.inputs
    assert q.home_form is not None and q.home_form["form_5"] == 2.0
    assert q.away_form is not None and q.away_form["form_5"] == 1.0


async def test_quant_continues_when_form_missing(
    mcp_client_factory: Callable[..., MockMCPClient], model: FakeModel
) -> None:
    mcp_client_factory(match_info=MATCH_INFO)
    result = await quant.run(loaded_state())
    assert result["quant_baseline"]["selection_prob"] == 0.5
    assert "errors" not in result
    assert model.inputs[0].home_form is None


async def test_quant_continues_when_mcp_fails(mcp_client: MockMCPClient, model: FakeModel) -> None:
    mcp_client.raise_on = {"get_team_form": RuntimeError("connection closed")}
    result = await quant.run(loaded_state())
    assert result["quant_baseline"]["selection_prob"] == 0.5
    assert "team form not loaded" in result["errors"][0]


@pytest.fixture
def fake_llm(monkeypatch: pytest.MonkeyPatch) -> FakeStructuredLLM:
    verdict = CANNED[MovementVerdict].model_copy(
        update={"citations": ["news:0", "precedent:1", "precedent:9"]}
    )
    model = FakeStructuredLLM({MovementVerdict: verdict})
    monkeypatch.setattr(llm, "get_deep_llm", lambda: model)
    return model


async def test_line_analyst_uses_mcp_for_precedents(
    mcp_client: MockMCPClient, fake_llm: FakeStructuredLLM
) -> None:
    result = await line_analyst.run(loaded_state())
    (search,) = mcp_client.calls_to("search_precedents")
    assert search["query"].startswith("Arsenal vs Chelsea, league EPL, selection 1x2_home")
    assert len(mcp_client.calls_to("search_news")) == 1
    assert "precedent:1 — Steam move across 3 sharp books | type=sharp" in fake_llm.prompts[0]
    assert len(result["precedents"]) == 2
    assert result["trace"][0]["summary"].endswith(", 2 precedents, 1 citations dropped")
    # The unknown item is dropped.
    assert result["movement_analysis"]["citations"] == ["news:0", "precedent:1"]


async def test_line_analyst_drops_weak_precedents(
    mcp_client: MockMCPClient, fake_llm: FakeStructuredLLM
) -> None:
    mcp_client.precedents = [make_precedent("unrelated", 0.12)]
    result = await line_analyst.run(loaded_state())
    assert result["precedents"] == []
    assert "No precedents available." in fake_llm.prompts[0]
    assert "unrelated" not in fake_llm.prompts[0]


async def test_line_analyst_handles_precedent_error(
    mcp_client: MockMCPClient, fake_llm: FakeStructuredLLM
) -> None:
    mcp_client.raise_on = {"search_precedents": RuntimeError("connection closed")}
    result = await line_analyst.run(loaded_state())
    assert result["movement_analysis"]["type"] == "sharp"
    assert "precedent search failed" in result["errors"][0]
    assert "No precedents available." in fake_llm.prompts[0]
