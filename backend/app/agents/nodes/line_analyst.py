"""Classify why the odds moved, with the deep LLM."""

from typing import Any

from app.agents import llm
from app.agents.nodes._base import (
    NodeResult,
    cited_indices,
    describe_error,
    match_label,
    movement_text,
    node,
    state_movement,
    to_json,
)
from app.agents.odds import current_prices
from app.agents.prompts import render_prompt
from app.agents.schemas import MovementVerdict
from app.agents.state import MARKET_GROUPS, OdyxState, market_group_of
from app.core.config import get_settings
from app.mcp_server.client import get_mcp_client

NEWS_BODY_CHARS = 200
MAX_PRECEDENTS = 5

UNAVAILABLE = MovementVerdict(
    type="none", direction="none", confidence=0.0, reasoning="LLM unavailable"
).model_dump()


async def _search_precedents(state: OdyxState) -> list[dict[str, Any]]:
    """Return past movements that resemble this one.

    Weak matches are dropped. With EMBEDDING_FAST=true that is nearly all of them, because
    hash embeddings only match identical text.
    """
    match = state.get("match_info")
    if match is None:
        return []
    movement = state_movement(state)
    moved = movement.movement_pct if movement else 0.0
    client = await get_mcp_client()
    precedents = await client.search_precedents(
        query=(
            f"{match['home_team']} vs {match['away_team']}, {state['selection']}, "
            f"movement {moved:.1%}"
        ),
        k=MAX_PRECEDENTS,
        league=match["league"],
    )
    minimum = get_settings().precedent_min_similarity
    return [item for item in precedents if item["similarity"] >= minimum]


def _odds_table(state: OdyxState) -> str:
    limit = get_settings().line_analyst_max_ticks_in_prompt
    rows = [
        f"| {tick['timestamp_iso']} | {tick['bookmaker']} | {tick['price']} |"
        for tick in state.get("odds_history", [])[-limit:]
    ]
    return "\n".join(["| time | bookmaker | price |", "| --- | --- | --- |", *rows])


def _market_summary(state: OdyxState) -> str:
    lines = []
    for member in MARKET_GROUPS[market_group_of(state["selection"])]:
        ticks = [tick for tick in state.get("market_context_ticks", []) if tick["market"] == member]
        prices = ", ".join(f"{book} {price:.3f}" for book, price in current_prices(ticks).items())
        lines.append(f"- {member}: {prices or 'no price'}")
    return "\n".join(lines)


def _news_list(state: OdyxState) -> str:
    lines = [
        f"news:{index} | {item['source']} | {item['published_at_iso']} | {item['title']} | "
        f"{' '.join(item['body'].split())[:NEWS_BODY_CHARS]}"
        for index, item in enumerate(state.get("news_items", []))
    ]
    return "\n".join(lines) or "no news available"


def _precedent_list(precedents: list[dict[str, Any]]) -> str:
    lines = [
        f"precedent:{index} | {item['summary']} (type={item['movement_type']}, "
        f"league={item['league']}, similarity={item['similarity']:.2f})"
        for index, item in enumerate(precedents)
    ]
    return "\n".join(lines) or "No precedents available."


def _build_context(state: OdyxState, precedents: list[dict[str, Any]]) -> str:
    baseline = state.get("quant_baseline") or {}
    keys = ("home_prob", "draw_prob", "away_prob", "selection_prob")
    sections = {
        "Match": match_label(state),
        "Analyzed selection": state["selection"],
        "Movement": movement_text(state_movement(state)),
        "Price history of the selection (most recent ticks, oldest first)": _odds_table(state),
        "Current prices in this market": _market_summary(state),
        "News, newest first": _news_list(state),
        "Quant baseline": to_json({key: baseline.get(key) for key in keys}),
        "Precedents (historical similar movements)": _precedent_list(precedents),
    }
    return "\n\n".join(f"### {title}\n{body}" for title, body in sections.items())


@node("line_analyst", fallback={"movement_analysis": UNAVAILABLE})
async def run(state: OdyxState) -> NodeResult:
    errors = []
    precedents: list[dict[str, Any]] = []
    try:
        precedents = await _search_precedents(state)
    except Exception as error:
        errors.append(f"precedents fetch failed: {describe_error(error)}")
    found = f", {len(precedents)} precedents" if precedents else ""

    try:
        verdict = await llm.ask(
            llm.get_deep_llm(),
            MovementVerdict,
            render_prompt("line_analyst", _build_context(state, precedents)),
        )
    except Exception as error:
        reason = describe_error(error)
        update = {"movement_analysis": UNAVAILABLE, "precedents": precedents}
        return NodeResult(update, f"error: {reason}{found}", [*errors, reason])

    # Drop citations of items that do not exist.
    citations = [
        f"{kind}:{index}"
        for kind, items in (("news", state.get("news_items", [])), ("precedent", precedents))
        for index in cited_indices(verdict.citations, items, kind)
    ]
    analysis = verdict.model_copy(update={"citations": citations})
    return NodeResult(
        {"movement_analysis": analysis.model_dump(), "precedents": precedents},
        f"type={verdict.type} dir={verdict.direction} conf={verdict.confidence:.2f}{found}",
        errors,
    )
