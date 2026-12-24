"""Decide the recommendation in code, then let the deep LLM explain it."""

from app.agents import llm
from app.agents.nodes._base import (
    NodeResult,
    describe_error,
    match_label,
    movement_text,
    node,
    state_movement,
    to_json,
)
from app.agents.odds import best_current_price, expected_value_pct
from app.agents.prompts import render_prompt
from app.agents.schemas import Recommendation, RiskAssessment
from app.agents.state import OdyxState

LLM_UNAVAILABLE = "LLM unavailable; deterministic recommendation used."

# An expected value within this many percent of zero counts as a fair price.
MIN_VALUE_EV_PCT = 2.0


def _compute_risk(
    prob: float,
    best_odds: float | None,
    movement_type: str,
    movement_conf: float,
    user_odds: float | None = None,
) -> tuple[Recommendation, float, float]:
    """Return the recommendation, its confidence and the expected value in percent.

    `best_odds` is the best price on offer now. Without one, the fair price is used. The
    user's own odds take precedence, because that is the bet being judged.
    """
    odds = user_odds or best_odds or 1.0 / prob
    ev_pct = expected_value_pct(prob, odds)

    recommendation: Recommendation
    if movement_type == "none" or movement_conf < 0.4:
        recommendation = "NO_SIGNAL"
    elif movement_type == "trap" and movement_conf > 0.7:
        recommendation = "TRAP_PASS"
    elif ev_pct > MIN_VALUE_EV_PCT and movement_conf > 0.6:
        recommendation = "VALUE"
    elif abs(ev_pct) < MIN_VALUE_EV_PCT and movement_type != "trap":
        recommendation = "WAIT"
    else:
        recommendation = "TRAP_PASS"

    confidence = 0.6 * movement_conf + 0.4 * min(1.0, abs(ev_pct) / 5.0)
    return recommendation, round(min(max(confidence, 0.0), 1.0), 2), ev_pct


def _assess(state: OdyxState) -> RiskAssessment:
    """Apply the rules to the state. The reasoning says that there was no LLM."""
    baseline = state.get("quant_baseline")
    movement = state.get("movement_analysis")
    recommendation, confidence, ev_pct = _compute_risk(
        prob=float(baseline["selection_prob"]) if baseline else 0.5,
        best_odds=best_current_price(state.get("odds_history", [])),
        movement_type=movement["type"] if movement else "none",
        movement_conf=float(movement["confidence"]) if movement else 0.0,
        user_odds=(state.get("bet_context") or {}).get("user_odds"),
    )
    return RiskAssessment(
        recommendation=recommendation,
        confidence=confidence,
        ev_pct=ev_pct,
        reasoning=LLM_UNAVAILABLE,
    )


def _build_context(state: OdyxState, assessment: RiskAssessment) -> str:
    baseline = state.get("quant_baseline") or {}
    return "\n\n".join(
        [
            f"Match: {match_label(state)}",
            f"Selection: {state['selection']}",
            to_json(
                {
                    "recommended_decision": assessment.recommendation,
                    "confidence": assessment.confidence,
                    "ev_pct": assessment.ev_pct,
                    "estimated_probability": baseline.get("selection_prob"),
                    "best_current_odds": best_current_price(state.get("odds_history", [])),
                    "user_odds": (state.get("bet_context") or {}).get("user_odds"),
                }
            ),
            f"Movement: {movement_text(state_movement(state))}",
            f"Movement analysis: {to_json(state.get('movement_analysis'))}",
        ]
    )


@node("risk_manager", fallback={"risk_assessment": None})
async def run(state: OdyxState) -> NodeResult:
    assessment = _assess(state)
    summary = (
        f"{assessment.recommendation} conf={assessment.confidence:.2f} ev={assessment.ev_pct:+.2f}%"
    )
    try:
        explained = await llm.ask(
            llm.get_deep_llm(),
            RiskAssessment,
            render_prompt("risk_manager", _build_context(state, assessment)),
        )
    except Exception as error:
        reason = describe_error(error)
        update = {"risk_assessment": assessment.model_dump()}
        return NodeResult(update, f"{summary}, no explanation: {reason}", [reason])

    # Only the words come from the LLM.
    assessment = assessment.model_copy(
        update={"reasoning": explained.reasoning, "risk_notes": explained.risk_notes}
    )
    return NodeResult({"risk_assessment": assessment.model_dump()}, summary)
