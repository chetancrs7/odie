"""Write the final report with the deep LLM."""

import copy
import json
from typing import Any

from app.agents import llm
from app.agents.nodes._base import (
    NodeResult,
    checked_claim,
    claim_citations,
    describe_error,
    match_label,
    movement_text,
    node,
    state_movement,
    to_json,
)
from app.agents.prompts import render_prompt
from app.agents.rag.citations import validate_and_resolve_citations
from app.agents.schemas import FinalReport
from app.agents.state import OdyxState

DISCLAIMER = "This is analytical output, not betting advice."

NO_ASSESSMENT = {"recommendation": "NO_SIGNAL", "confidence": 0.0, "ev_pct": 0.0}


STAKE_FIELDS = {
    "kelly_fraction_raw",
    "kelly_fraction",
    "suggested_stake",
    "suggested_stake_pct",
    "suggested_stake_amount",
    # Repeats the suggested stake
    "summary",
}


def _portfolio(state: OdyxState) -> dict[str, Any] | None:
    """Return the assessment of the user's bet as far as the report may use it.

    The stake follows from the expected value alone, so it can exist although the verdict
    advises against the bet. Then the writer does not get to see it.
    """
    portfolio = state.get("portfolio_assessment") or {}
    if portfolio.get("status") not in ("ok", "multi_partial"):
        return None
    if (state.get("risk_assessment") or NO_ASSESSMENT)["recommendation"] == "VALUE":
        return portfolio
    return {name: value for name, value in portfolio.items() if name not in STAKE_FIELDS}


def _citations(state: OdyxState) -> list[dict[str, Any]]:
    """Return a copy of the items that the line analyst cited, and the news about the claim.

    A state without `citation_objects`, for example one saved by an older version, still has
    the `news:N` strings, which are looked up in the match's news.
    """
    citations = state.get("citation_objects")
    if citations:
        citations = copy.deepcopy(citations)
    else:
        cited = (state.get("movement_analysis") or {}).get("citations", [])
        citations, _ = validate_and_resolve_citations(cited, state.get("news_items", []), [], [])
    # The line analyst may have cited the same story, under another kind and index.
    story = ("source", "title", "published_at")
    known = {tuple(item.get(name) for name in story) for item in citations}
    for item in claim_citations(state):
        key = tuple(item[name] for name in story)
        if key not in known:
            known.add(key)
            citations.append(item)
    return citations


def _numbered(citations: list[dict[str, Any]]) -> str:
    """List the citations with the numbers that the narrative refers to."""
    lines = [
        f"[{number}] {json.dumps(item, ensure_ascii=False)}"
        for number, item in enumerate(citations, start=1)
    ]
    return "\n".join(lines) or "none"


def _describe_claim(claim: dict[str, Any]) -> str:
    fields = (
        "claim_text",
        "status",
        "reasoning",
        "gap_minutes",
        "move_pct",
        "remaining_uncertainty",
    )
    news = [
        f"{item.get('title')} ({item.get('source')}, {item.get('published_at_iso')})"
        for item in claim.get("matched_news", [])
    ]
    return to_json({**{name: claim.get(name) for name in fields}, "matched_news": news})


def _build_context(state: OdyxState, citations: list[dict[str, Any]]) -> str:
    sections = {
        "Match": match_label(state),
        "Selection": state["selection"],
        "Movement": movement_text(state_movement(state)),
        "movement_analysis": to_json(state.get("movement_analysis")),
        "risk_assessment": to_json(state.get("risk_assessment")),
        "quant_baseline": to_json(state.get("quant_baseline")),
        "Citations (structured)": _numbered(citations),
    }
    claim = checked_claim(state)
    if claim:
        sections["claim_analysis"] = _describe_claim(claim)
    portfolio = _portfolio(state)
    if portfolio:
        sections["portfolio_assessment"] = to_json(portfolio)
    profile = state.get("user_profile")
    if profile:
        sections["user_profile"] = to_json({"risk_appetite": profile.get("risk_appetite")})
    return "\n\n".join(f"### {title}\n{body}" for title, body in sections.items())


UNAVAILABLE = FinalReport(
    verdict="NO_SIGNAL",
    confidence=0.0,
    ev_pct=0.0,
    summary="The report could not be written.",
    narrative="Analysis unavailable.",
).model_dump()


@node("synthesizer", fallback={"final_report": UNAVAILABLE})
async def run(state: OdyxState) -> NodeResult:
    risk = state.get("risk_assessment") or NO_ASSESSMENT
    verdict = risk["recommendation"]
    decided = {"verdict": verdict, "confidence": risk["confidence"], "ev_pct": risk["ev_pct"]}
    citations = _citations(state)
    try:
        report = await llm.ask(
            llm.get_deep_llm(),
            FinalReport,
            render_prompt("synthesizer", _build_context(state, citations)),
        )
    except Exception as error:
        reason = describe_error(error)
        report = FinalReport(
            **decided,
            summary="LLM unavailable for narrative",
            narrative=f"Analysis unavailable. Deterministic verdict used: {verdict}.",
        )
        return NodeResult(
            {"final_report": report.model_dump()},
            f"{verdict} without narrative: {reason}",
            [reason],
        )

    narrative = report.narrative.rstrip()
    if not narrative.endswith(DISCLAIMER):
        narrative = f"{narrative}\n\n{DISCLAIMER}"
    # Only the words come from the LLM.
    report = report.model_copy(update={**decided, "narrative": narrative, "citations": citations})
    return NodeResult(
        {"final_report": report.model_dump()},
        f"{verdict} conf={report.confidence:.2f}, narrative {len(narrative.split())} words",
    )
