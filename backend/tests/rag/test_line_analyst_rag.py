"""Tests for how line_analyst uses the retrieved items."""

from typing import Any

import pytest

from app.agents.nodes import line_analyst
from app.agents.schemas import MovementVerdict
from app.agents.state import OdyxState
from tests.agents.fake_llm import CANNED, FakeRawLLM, FakeStructuredLLM
from tests.agents.mock_mcp import MockMCPClient, make_related_news


def cite(fake_llm: FakeStructuredLLM, *citations: str) -> None:
    fake_llm.canned[MovementVerdict] = CANNED[MovementVerdict].model_copy(
        update={"citations": list(citations)}
    )


async def test_line_analyst_calls_retrieval_once(
    state: OdyxState,
    mcp_client: MockMCPClient,
    fake_llm: FakeStructuredLLM,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = []

    async def spy(client: Any, state: OdyxState) -> dict[str, Any]:
        calls.append(client)
        return {"precedents": [], "related_news": [], "errors": ["news search failed: x"]}

    monkeypatch.setattr(line_analyst, "retrieve_with_settings", spy)
    result = await line_analyst.run(state)
    assert calls == [mcp_client]
    assert result["errors"][0] == "line_analyst: news search failed: x"


async def test_line_analyst_populates_related_news(
    state: OdyxState, mcp_client: MockMCPClient, fake_llm: FakeStructuredLLM
) -> None:
    mcp_client.related_news = [make_related_news(50)]
    result = await line_analyst.run(state)
    assert [item["id"] for item in result["related_news"]] == [50]
    assert "2 precedents, 1 related news" in result["trace"][0]["summary"]


async def test_line_analyst_populates_citation_objects(
    state: OdyxState, mcp_client: MockMCPClient, fake_llm: FakeStructuredLLM
) -> None:
    cite(fake_llm, "precedent:1", "news:0")
    result = await line_analyst.run(state)
    news, precedent = result["citation_objects"]
    assert news["title"] == state["news_items"][0]["title"]
    assert precedent["summary"] == mcp_client.precedents[1]["summary"]
    assert result["movement_analysis"]["citations"] == ["news:0", "precedent:1"]
    assert "errors" not in result


async def test_line_analyst_drops_invalid_citations(
    state: OdyxState, mcp_client: MockMCPClient, fake_llm: FakeStructuredLLM
) -> None:
    cite(fake_llm, "precedent:99", "news:0")
    result = await line_analyst.run(state)
    assert [item["kind"] for item in result["citation_objects"]] == ["news"]
    assert result["errors"] == ["line_analyst: dropped 1 invalid citations: ['precedent:99']"]
    assert result["trace"][0]["summary"].endswith(", 1 citations dropped")


async def test_line_analyst_prompt_includes_all_three_sections(
    state: OdyxState, mcp_client: MockMCPClient, fake_llm: FakeStructuredLLM
) -> None:
    cite(fake_llm)
    mcp_client.related_news = [make_related_news(50)]
    await line_analyst.run(state)
    (prompt,) = fake_llm.prompts
    assert "## Match News (cite as news:N)\nnews:0 — BBC Sport | Chelsea striker" in prompt
    assert "## Related News (cite as related_news:N)\nrelated_news:0 — ESPN | " in prompt
    assert "## Precedents (cite as precedent:N)\nprecedent:0 — Sharp move" in prompt


async def test_line_analyst_no_precedents_still_runs(
    state: OdyxState, mcp_client: MockMCPClient, fake_llm: FakeStructuredLLM
) -> None:
    cite(fake_llm)
    mcp_client.precedents = []
    result = await line_analyst.run(state)
    assert result["movement_analysis"]["type"] == "sharp"
    assert "No precedents available." in fake_llm.prompts[0]


async def test_line_analyst_keeps_results_when_the_llm_fails(
    state: OdyxState, mcp_client: MockMCPClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        line_analyst.llm, "get_deep_llm", lambda: FakeRawLLM(TimeoutError("too slow"))
    )
    result = await line_analyst.run(state)
    assert result["movement_analysis"]["type"] == "none"
    assert result["citation_objects"] == []
    assert len(result["precedents"]) == 2
