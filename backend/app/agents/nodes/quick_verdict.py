"""Quick mode: one small LLM call instead of the deep pipeline."""

from app.agents import llm
from app.agents.nodes._base import (
    NodeResult,
    describe_error,
    match_label,
    movement_text,
    node,
    state_movement,
)
from app.agents.nodes.risk_manager import MIN_VALUE_EV_PCT
from app.agents.odds import best_current_price, expected_value_pct, implied_probability
from app.agents.prompts import render_prompt
from app.agents.schemas import FinalReport
from app.agents.state import OdyxState

QUICK_MODE_NOTE = "Quick take — run deep analysis for full reasoning and citations."

UNAVAILABLE = {
    **FinalReport(
        verdict="NO_SIGNAL",
        confidence=0.0,
        ev_pct=0.0,
        summary="LLM unavailable",
        narrative="Analysis unavailable: the language model could not be reached.",
    ).model_dump(),
    "quick_mode_note": QUICK_MODE_NOTE,
}


def _estimate(state: OdyxState) -> tuple[float, float]:
    """Return the selection's probability and its expected value at the best current price."""
    baseline = state.get("quant_baseline")
    if baseline:
        probability = float(baseline["selection_prob"])
    else:
        # Quick mode skips the quant model, so this is the market's own estimate.
        ticks = state.get("market_context_ticks", [])
        probability = implied_probability(ticks, state["selection"])
    price = best_current_price(state.get("odds_history", []))
    return probability, expected_value_pct(probability, price) if price else 0.0


@node("quick_verdict", fallback={"final_report": UNAVAILABLE})
async def run(state: OdyxState) -> NodeResult:
    probability, ev_pct = _estimate(state)
    context = "\n".join(
        [
            f"Match: {match_label(state)}",
            f"Selection: {state['selection']}",
            f"Movement: {movement_text(state_movement(state))}",
            f"Estimated probability of the selection: {probability:.3f}",
            f"ev_pct: {ev_pct}",
        ]
    )
    try:
        report = await llm.ask(
            llm.get_quick_llm(), FinalReport, render_prompt("quick_verdict", context)
        )
    except Exception as error:
        reason = describe_error(error)
        return NodeResult({"final_report": UNAVAILABLE}, f"error: {reason}", [reason])

    # The LLM does no arithmetic, and must not call a bet value when the numbers say otherwise.
    contradicts = report.verdict == "VALUE" and ev_pct <= MIN_VALUE_EV_PCT
    report = report.model_copy(
        update={
            "verdict": "WAIT" if contradicts else report.verdict,
            "ev_pct": ev_pct,
            "bull_case": [],
            "bear_case": [],
            "risk_notes": [],
            "citations": [],
        }
    )
    return NodeResult(
        {"final_report": {**report.model_dump(), "quick_mode_note": QUICK_MODE_NOTE}},
        f"quick verdict: {report.verdict} ({report.confidence:.2f})",
    )
