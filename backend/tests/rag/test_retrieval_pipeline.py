"""Tests for the search queries, reranking and retrieval."""

from typing import Any

import pytest

from app.agents.rag import rerank as rerank_module
from app.agents.rag.query import (
    build_news_query,
    build_precedent_query,
    movement_stats,
    precedent_keyword,
)
from app.agents.rag.rerank import rerank
from app.agents.rag.retrieve import retrieve_context
from app.agents.state import OdyxState, new_state
from tests.agents.mock_mcp import MockMCPClient, make_precedent, make_related_news
from tests.agents.samples import MATCH_ID, make_data, make_ticks

OPTIONS: dict[str, Any] = {
    "k_precedents": 5,
    "k_news": 5,
    "rerank_enabled": False,
    "rerank_model": "unused",
    "rerank_pool_size": 20,
    "min_similarity": 0.35,
    "keyword_hybrid": True,
}


def test_build_precedent_query_contains_required_segments(state: OdyxState) -> None:
    assert build_precedent_query(state) == (
        "Arsenal vs Chelsea, league EPL, selection 1x2_home, "
        "odds down from 1.900 to 1.850 (-2.6%), range 1.85-1.90, n_ticks 2, "
        "quant favorite home (p=0.52), news hints: Chelsea striker ruled out, "
        "sibling markets: 1x2_draw@3.600, 1x2_away@4.200"
    )


def test_build_precedent_query_with_missing_data() -> None:
    assert build_precedent_query(new_state(MATCH_ID, "ou25_over")) == "selection ou25_over"


def test_precedent_query_ignores_the_model_outside_1x2(state: OdyxState) -> None:
    state["selection"] = "ou25_over"
    assert "quant favorite" not in build_precedent_query(state)


def test_build_news_query_is_short_and_keyword_dense(state: OdyxState) -> None:
    query = build_news_query(state)
    assert query == "Arsenal Chelsea 1x2_home injury lineup team news"
    assert len(query) < 200


def test_movement_stats_empty() -> None:
    assert movement_stats([]) == {}


def test_movement_stats_computes_pct() -> None:
    assert movement_stats(make_ticks([1.90, 1.95, 1.82])) == {
        "opening_price": 1.90,
        "current_price": 1.82,
        "min_price": 1.82,
        "max_price": 1.95,
        "movement_pct": -4.21,
        "direction": "down",
        "n_ticks": 3,
    }
    assert movement_stats(make_ticks([1.9, 2.0]))["direction"] == "up"
    assert movement_stats(make_ticks([1.9, 2.0, 1.9]))["direction"] == "flat"


def test_movement_stats_never_compares_bookmakers() -> None:
    ticks = [*make_ticks([2.0]), *make_ticks([1.8, 1.79], bookmaker="Bet365")]
    assert movement_stats(ticks)["movement_pct"] == -0.56


@pytest.mark.parametrize(
    ("prices", "title", "keyword"),
    [
        ([2.0, 1.9], "Injury news", "sharp"),
        ([2.0, 1.95], "Injury news", "injury"),
        ([2.0, 1.95], "Coach confident", None),
        ([1.9, 2.0], "Coach confident", None),
    ],
)
def test_precedent_keyword(prices: list[float], title: str, keyword: str | None) -> None:
    state = new_state(MATCH_ID, "1x2_home")
    state.update(make_data(prices))  # type: ignore[typeddict-item]
    state["news_items"] = [{**state["news_items"][0], "title": title}]
    assert precedent_keyword(state) == keyword


ITEMS = [{"id": 1, "summary": "a"}, {"id": 2, "summary": "bbb"}, {"id": 3, "summary": None}]


def test_rerank_sorts_by_score(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeModel:
        def predict(self, pairs: list[tuple[str, str]]) -> list[float]:
            return [float(len(text)) for _, text in pairs]

    monkeypatch.setattr(rerank_module, "_load_cross_encoder", lambda name: FakeModel())
    result = rerank("q", ITEMS, text_field="summary", top_k=2)
    assert [(item["id"], item["rerank_score"]) for item in result] == [(2, 3.0), (1, 1.0)]
    assert "rerank_score" not in ITEMS[1]
    # Nothing to rank
    assert rerank("q", [], text_field="summary", top_k=2) == []
    assert rerank(" ", ITEMS, text_field="summary", top_k=2) == ITEMS[:2]


def test_rerank_graceful_failure(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail(name: str) -> None:
        raise OSError("no disk space")

    monkeypatch.setattr(rerank_module, "_load_cross_encoder", fail)
    assert rerank("q", ITEMS, text_field="summary", top_k=2) == ITEMS[:2]
    assert "WARN: rerank failed (OSError: no disk space)" in capsys.readouterr().err


async def test_rerank_disabled_returns_top_k(state: OdyxState, mcp_client: MockMCPClient) -> None:
    result = await retrieve_context(mcp_client, state, **{**OPTIONS, "k_precedents": 1})
    assert result["precedents"] == mcp_client.precedents[:1]


async def test_retrieve_context_reranks(
    state: OdyxState, mcp_client: MockMCPClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Reverse:
        def predict(self, pairs: list[tuple[str, str]]) -> list[float]:
            return [float(index) for index in range(len(pairs))]

    monkeypatch.setattr(rerank_module, "_load_cross_encoder", lambda name: Reverse())
    result = await retrieve_context(mcp_client, state, **{**OPTIONS, "rerank_enabled": True})
    summaries = [item["summary"] for item in result["precedents"]]
    assert summaries == [item["summary"] for item in reversed(mcp_client.precedents)]


async def test_retrieve_context_orchestrates_both_tools(
    state: OdyxState, mcp_client: MockMCPClient
) -> None:
    mcp_client.related_news = [make_related_news(50)]
    result = await retrieve_context(mcp_client, state, **OPTIONS)
    (precedents,) = mcp_client.calls_to("search_precedents")
    assert precedents["query"] == build_precedent_query(state)
    assert precedents["k"] == 20
    (news,) = mcp_client.calls_to("search_news")
    assert news["exclude_match_id"] == state["match_id"]
    assert (news["league"], news["match_id"]) == ("EPL", None)
    assert result["errors"] == []
    assert result["stats"] == {
        "precedents_raw": 2,
        "precedents_kept": 2,
        "news_raw": 1,
        "news_kept": 1,
    }


async def test_retrieve_context_filters_by_min_similarity(
    state: OdyxState, mcp_client: MockMCPClient
) -> None:
    mcp_client.precedents = [make_precedent("close", 0.35), make_precedent("weak", 0.2)]
    mcp_client.related_news = [make_related_news(50, similarity=0.2)]
    result = await retrieve_context(mcp_client, state, **OPTIONS)
    assert [item["summary"] for item in result["precedents"]] == ["close"]
    assert result["related_news"] == []


@pytest.mark.parametrize(
    ("tool", "empty", "filled"),
    [
        ("search_news", "related_news", "precedents"),
        ("search_precedents", "precedents", "related_news"),
    ],
)
async def test_retrieve_context_handles_search_error(
    state: OdyxState, mcp_client: MockMCPClient, tool: str, empty: str, filled: str
) -> None:
    mcp_client.related_news = [make_related_news(50)]
    mcp_client.raise_on = {tool: RuntimeError("connection closed")}
    result = await retrieve_context(mcp_client, state, **OPTIONS)
    assert result[empty] == []
    assert result[filled]
    assert "connection closed" in result["errors"][0]


async def test_retrieve_context_dedupes_related_news(
    state: OdyxState, mcp_client: MockMCPClient
) -> None:
    mcp_client.related_news = [
        make_related_news(state["news_items"][0]["id"]),
        make_related_news(50),
        make_related_news(51, match_id=MATCH_ID),
    ]
    result = await retrieve_context(mcp_client, state, **OPTIONS)
    assert [item["id"] for item in result["related_news"]] == [50]


async def test_retrieve_context_keyword_derivation(
    state: OdyxState, mcp_client: MockMCPClient
) -> None:
    state["odds_history"] = make_ticks([2.0, 1.9])
    await retrieve_context(mcp_client, state, **OPTIONS)
    await retrieve_context(mcp_client, state, **{**OPTIONS, "keyword_hybrid": False})
    keywords = [call["keyword"] for call in mcp_client.calls_to("search_precedents")]
    assert keywords == ["sharp", None]
