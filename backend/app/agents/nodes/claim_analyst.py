"""Check whether a user's claim is already in the price.

Code decides and the deep LLM only explains. The verdict of the analysis does not depend on it.
"""

from typing import Any, cast

from app.agents import llm
from app.agents.nodes._base import NodeResult, describe_error, match_label, node, to_json
from app.agents.prompts import render_prompt
from app.agents.schemas import ClaimAnalysis, ClaimExplanation
from app.agents.state import OdyxState
from app.core.config import get_settings
from app.core.guardrails import check_user_claim_async, filter_output_text
from app.mcp_server.client import get_mcp_client
from app.services.claim_check import (
    NEWS_FIELDS,
    build_evidence,
    classify_claim,
    compute_timeline,
    filter_relevant_news,
)

MAX_MATCHED_NEWS = 3
LLM_UNAVAILABLE = "LLM explanation unavailable; deterministic classification used."
SEARCH_FAILED = "The news search failed, so the claim could not be checked."


def _error_result(claim: str, reason: str, summary: str, error: str) -> NodeResult:
    analysis = ClaimAnalysis(status="error", claim_text=claim[:200], remaining_uncertainty=reason)
    return NodeResult({"claim_analysis": analysis.model_dump()}, summary, [error])


async def _search_news(state: OdyxState, claim: str) -> list[dict[str, Any]]:
    """Search only the news of this match.

    Its odds say nothing about when the market learned of news from another match.
    """
    client = await get_mcp_client()
    news: list[dict[str, Any]] = await client.search_news(
        query=claim, k=get_settings().claim_news_top_k, match_id=state["match_id"]
    )
    return news


def _build_context(
    state: OdyxState,
    claim: str,
    decision: dict[str, Any],
    timeline: dict[str, Any],
    news: list[dict[str, Any]],
) -> str:
    matched = [
        {name: item.get(name) for name in ("title", "source", "published_at_iso")}
        for item in news[:MAX_MATCHED_NEWS]
    ]
    precedents = [item.get("summary") for item in (state.get("precedents") or [])[:2]]
    sections = {
        "Match": match_label(state),
        "Selection": state["selection"],
        "Claim": to_json(claim),
        "Classification": to_json(decision),
        "Timeline": to_json(timeline),
        "matched_news": to_json(matched),
        "Similar past movements": to_json(precedents),
    }
    return "\n\n".join(f"### {title}\n{body}" for title, body in sections.items())


def _trace_summary(analysis: ClaimAnalysis) -> str:
    parts = [f"status={analysis.status} conf={analysis.confidence:.2f}"]
    if analysis.gap_minutes is not None:
        parts.append(f"gap={analysis.gap_minutes:.0f}min")
    if analysis.move_pct is not None:
        parts.append(f"move={analysis.move_pct:+.1f}%")
    if analysis.matched_news:
        parts.append(f"{len(analysis.matched_news)} news")
    if analysis.evidence:
        parts.append(f"evidence={len(analysis.evidence)}")
    return " ".join(parts)


async def _check(state: OdyxState, claim: str) -> NodeResult:
    settings = get_settings()
    errors: list[str] = []

    news: list[dict[str, Any]] = []
    try:
        news = filter_relevant_news(
            await _search_news(state, claim), settings.claim_news_min_similarity
        )
    except Exception as error:
        errors.append(f"news search failed: {describe_error(error)}")

    timeline = compute_timeline(
        cast(list[dict[str, Any]], state.get("odds_history") or []),
        news[0] if news else None,
        move_threshold_pct=settings.claim_move_threshold_pct,
    )
    decision = classify_claim(
        has_relevant_news=bool(news),
        timeline=timeline,
        partial_move_threshold_pct=settings.claim_partial_move_threshold_pct,
        timeline_window_hours=settings.claim_timeline_window_hours,
        news_max_age_hours=settings.claim_news_max_age_hours,
    )
    if errors:
        decision["reasoning"] = SEARCH_FAILED

    try:
        explanation = await llm.ask(
            llm.get_deep_llm(),
            ClaimExplanation,
            render_prompt("claim_analyst", _build_context(state, claim, decision, timeline, news)),
        )
    except Exception as error:
        errors.append(f"LLM failed: {describe_error(error)}")
        explanation = ClaimExplanation(
            reasoning=decision["reasoning"], remaining_uncertainty=LLM_UNAVAILABLE
        )
    reasoning, flags = filter_output_text(explanation.reasoning or decision["reasoning"])
    uncertainty, more_flags = filter_output_text(explanation.remaining_uncertainty)
    if flags or more_flags:
        errors.append(f"output guardrail flags: {flags + more_flags}")

    # Only the two texts come from the LLM.
    analysis = ClaimAnalysis(
        status=decision["status"],
        claim_text=claim,
        confidence=decision["confidence"],
        reasoning=reasoning,
        published_at_iso=timeline["news_published_at_iso"],
        line_moved_at_iso=timeline["first_move_at_iso"],
        gap_minutes=timeline["gap_minutes"],
        move_pct=timeline["move_pct"],
        matched_news=[
            {name: item.get(name) for name in NEWS_FIELDS} for item in news[:MAX_MATCHED_NEWS]
        ],
        evidence=build_evidence(news, state.get("precedents") or []),
        remaining_uncertainty=uncertainty,
    )
    return NodeResult({"claim_analysis": analysis.model_dump()}, _trace_summary(analysis), errors)


@node("claim_analyst", fallback={"claim_analysis": None})
async def run(state: OdyxState) -> NodeResult:
    claim = state.get("user_claim") or ""
    if not claim.strip():
        # The routing only comes here with a claim, so this is just a safeguard.
        skipped = ClaimAnalysis(status="skipped", claim_text="").model_dump()
        return NodeResult({"claim_analysis": skipped}, "skipped (no claim)")
    try:
        # The API has checked the claim already, but the command line runner does not.
        checked = await check_user_claim_async(claim)
        if not checked.allowed:
            categories = ", ".join(checked.categories)
            return _error_result(
                claim,
                f"Claim blocked by guardrails: {categories}",
                "error: guardrail blocked",
                f"guardrail blocked claim ({categories})",
            )
        return await _check(state, checked.sanitized_text)
    except Exception as error:
        reason = describe_error(error)
        return _error_result(
            claim, f"Internal error: {type(error).__name__}", f"error: {reason}", reason
        )
