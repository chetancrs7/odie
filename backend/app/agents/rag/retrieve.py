"""Search for precedents and related news, and keep the best of both."""

import asyncio
from collections.abc import Awaitable
from typing import Any

from app.agents.nodes._base import describe_error
from app.agents.rag.query import build_news_query, build_precedent_query, precedent_keyword
from app.agents.rag.rerank import rerank
from app.agents.state import OdyxState
from app.core.config import get_settings


async def retrieve_context(
    client: Any,
    state: OdyxState,
    *,
    k_precedents: int,
    k_news: int,
    rerank_enabled: bool,
    rerank_model: str,
    rerank_pool_size: int,
    min_similarity: float,
    keyword_hybrid: bool,
) -> dict[str, Any]:
    """Return `precedents`, `related_news`, `errors` and `stats`.

    A failed search adds an error and leaves its list empty. Reranking happens here and not
    in the MCP server, which stays a plain data source without a second model.
    """
    errors: list[str] = []

    async def search(kind: str, call: Awaitable[list[dict[str, Any]]]) -> list[dict[str, Any]]:
        try:
            return await call
        except Exception as error:
            errors.append(f"{kind} search failed: {describe_error(error)}")
            return []

    async def keep_best(
        query: str, items: list[dict[str, Any]], text_field: str, k: int
    ) -> list[dict[str, Any]]:
        close = [item for item in items if item["similarity"] >= min_similarity]
        if not rerank_enabled or not close:
            return close[:k]
        # In a thread, because the model would block the event loop.
        return await asyncio.to_thread(
            rerank, query, close, text_field=text_field, top_k=k, model_name=rerank_model
        )

    precedent_query = build_precedent_query(state)
    raw_precedents = await search(
        "precedent",
        client.search_precedents(
            query=precedent_query,
            k=rerank_pool_size,
            keyword=precedent_keyword(state) if keyword_hybrid else None,
        ),
    )
    precedents = await keep_best(precedent_query, raw_precedents, "summary", k_precedents)

    # News about this match is already in the state, so only other matches are searched.
    match = state.get("match_info")
    news_query = build_news_query(state)
    raw_news = await search(
        "news",
        client.search_news(
            query=news_query,
            k=rerank_pool_size,
            league=match["league"] if match else None,
            exclude_match_id=state["match_id"],
        ),
    )
    known_ids = {item["id"] for item in state.get("news_items", [])}
    other_news = [
        item
        for item in raw_news
        if item["id"] not in known_ids and item.get("match_id") != state["match_id"]
    ]
    # Titles are short and carry the news. Reranking whole bodies would be slower.
    related_news = await keep_best(news_query, other_news, "title", k_news)

    return {
        "precedents": precedents,
        "related_news": related_news,
        "errors": errors,
        "stats": {
            "precedents_raw": len(raw_precedents),
            "precedents_kept": len(precedents),
            "news_raw": len(raw_news),
            "news_kept": len(related_news),
        },
    }


async def retrieve_with_settings(client: Any, state: OdyxState) -> dict[str, Any]:
    """Call `retrieve_context` with the configured options."""
    settings = get_settings()
    return await retrieve_context(
        client,
        state,
        k_precedents=settings.rag_top_k_precedents,
        k_news=settings.rag_top_k_news,
        rerank_enabled=settings.rag_rerank_enabled,
        rerank_model=settings.rag_rerank_model,
        rerank_pool_size=settings.rag_rerank_pool_size,
        min_similarity=settings.rag_min_similarity,
        keyword_hybrid=settings.rag_keyword_hybrid_enabled,
    )
