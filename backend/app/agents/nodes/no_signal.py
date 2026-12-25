"""End the run early when there is nothing to analyze. No LLM."""

from typing import Any

from app.agents.nodes._base import NodeResult, checked_claim, claim_citations, node, state_movement
from app.agents.schemas import FinalReport
from app.agents.state import OdyxState
from app.core.config import get_settings


def _build_report(
    summary: str, narrative: str, citations: list[dict[str, Any]] | None = None
) -> FinalReport:
    return FinalReport(
        verdict="NO_SIGNAL",
        confidence=0.0,
        ev_pct=0.0,
        summary=summary,
        narrative=narrative,
        citations=citations or [],
    )


@node(
    "no_signal",
    fallback={
        "final_report": _build_report(
            "Upstream error.", "## No signal\n\nThe analysis could not be completed."
        ).model_dump()
    },
)
async def run(state: OdyxState) -> NodeResult:
    settings = get_settings()
    movement = state_movement(state)
    # A missing match means that loading failed. Other errors do not lead here.
    if state.get("errors") and not state.get("match_info"):
        summary = "Upstream error."
        reason = "The match data could not be loaded."
    elif movement is None or movement.n_ticks < settings.movement_min_ticks:
        summary = "Insufficient data to analyze."
        count = movement.n_ticks if movement else 0
        reason = (
            f"There are {count} odds ticks for this selection, and at least "
            f"{settings.movement_min_ticks} are needed."
        )
    else:
        threshold = f"{settings.movement_no_signal_threshold:.0%}"
        summary = f"Line movement below threshold (< {threshold})."
        reason = f"A movement under {threshold} is normal noise and does not need an explanation."
    if movement:
        reason += f" The largest movement at one bookmaker was {movement.movement_pct:.1%}."

    narrative = f"## No signal\n\n{reason}"
    claim = checked_claim(state)
    if claim:
        about_claim = f"{claim['reasoning']} {claim['remaining_uncertainty']}".strip()
        narrative += f"\n\n## About your claim\n\n{about_claim}"
    report = _build_report(summary, narrative, claim_citations(state))
    return NodeResult({"final_report": report.model_dump()}, f"short-circuit: {summary}")
