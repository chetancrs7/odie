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

NEWS_BODY_CHARS = 200

UNAVAILABLE = MovementVerdict(
    type="none", direction="none", confidence=0.0, reasoning="LLM unavailable"
).model_dump()


async def _retrieve_precedents(query: str, k: int, league: str | None) -> list[dict[str, Any]]:
    """Return the k past movements most similar to `query`.

    This is the seam that feat/rag fills with a pgvector search. Until then there are none.
    """
    return []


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
        "Precedents": to_json(precedents) if precedents else "no precedents available",
    }
    return "\n\n".join(f"### {title}\n{body}" for title, body in sections.items())


@node("line_analyst", fallback={"movement_analysis": UNAVAILABLE})
async def run(state: OdyxState) -> NodeResult:
    match = state.get("match_info")
    movement = state_movement(state)
    teams = f"{match['home_team']} vs {match['away_team']}" if match else "unknown match"
    moved = movement.movement_pct if movement else 0.0
    precedents = await _retrieve_precedents(
        f"{teams}, {state['selection']}, movement {moved:.1%}",
        k=5,
        league=match["league"] if match else None,
    )
    try:
        verdict = await llm.ask(
            llm.get_deep_llm(),
            MovementVerdict,
            render_prompt("line_analyst", _build_context(state, precedents)),
        )
    except Exception as error:
        reason = describe_error(error)
        update = {"movement_analysis": UNAVAILABLE, "precedents": precedents}
        return NodeResult(update, f"error: {reason}", [reason])

    # Drop citations of news items that do not exist.
    indices = cited_indices(verdict.citations, state.get("news_items", []))
    analysis = verdict.model_copy(update={"citations": [f"news:{index}" for index in indices]})
    return NodeResult(
        {"movement_analysis": analysis.model_dump(), "precedents": precedents},
        f"type={verdict.type} dir={verdict.direction} conf={verdict.confidence:.2f}",
    )
