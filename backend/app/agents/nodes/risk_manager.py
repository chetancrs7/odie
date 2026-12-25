"""Decide the recommendation in code, then let the deep LLM explain it."""

from typing import Any, Literal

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
from app.core.config import Settings, get_settings

LLM_UNAVAILABLE = "LLM unavailable; deterministic recommendation used."

# An expected value within this many percent of zero counts as a fair price.
MIN_VALUE_EV_PCT = 2.0

MUTUALLY_EXCLUSIVE = "Bet contains mutually exclusive selections and cannot be placed together. "
MAX_REASONING_LENGTH = 500

Appetite = Literal["conservative", "balanced", "aggressive"]


def resolve_appetite(profile: dict[str, Any] | None) -> Appetite:
    """Return the user's risk appetite. Without a valid one, as for guests, it is balanced."""
    appetite = profile.get("risk_appetite") if isinstance(profile, dict) else None
    if appetite == "conservative":
        return "conservative"
    return "aggressive" if appetite == "aggressive" else "balanced"


def thresholds_for(appetite: Appetite, settings: Settings | None = None) -> tuple[float, float]:
    """Return the expected value in percent and the confidence that VALUE has to exceed."""
    settings = settings or get_settings()
    return {
        "conservative": (
            settings.risk_conservative_min_ev_pct,
            settings.risk_conservative_min_conf,
        ),
        "balanced": (settings.risk_balanced_min_ev_pct, settings.risk_balanced_min_conf),
        "aggressive": (settings.risk_aggressive_min_ev_pct, settings.risk_aggressive_min_conf),
    }[appetite]


def _compute_risk(
    prob: float,
    best_odds: float | None,
    movement_type: str,
    movement_conf: float,
    user_odds: float | None = None,
    *,
    appetite: Appetite = "balanced",
    thresholds: tuple[float, float] | None = None,
) -> tuple[Recommendation, float, float]:
    """Return the recommendation, its confidence and the expected value in percent.

    `best_odds` is the best price on offer now. Without one, the fair price is used. The
    user's own odds take precedence, because that is the bet being judged. `thresholds`
    replaces the ones that the settings have for the appetite.
    """
    min_ev_pct, min_conf = thresholds or thresholds_for(appetite)
    odds = user_odds or best_odds or 1.0 / prob
    ev_pct = expected_value_pct(prob, odds)

    recommendation: Recommendation
    if movement_type == "none" or movement_conf < 0.4:
        recommendation = "NO_SIGNAL"
    elif movement_type == "trap" and movement_conf > 0.7:
        recommendation = "TRAP_PASS"
    elif ev_pct > min_ev_pct and movement_conf > min_conf:
        recommendation = "VALUE"
    elif -MIN_VALUE_EV_PCT < ev_pct < max(min_ev_pct, MIN_VALUE_EV_PCT) and movement_type != "trap":
        # The lower limit is the same for everyone. If it followed the appetite, conservative
        # users would get WAIT instead of TRAP_PASS for a losing price.
        recommendation = "WAIT"
    else:
        recommendation = "TRAP_PASS"

    confidence = 0.6 * movement_conf + 0.4 * min(1.0, abs(ev_pct) / 5.0)
    return recommendation, round(min(max(confidence, 0.0), 1.0), 2), ev_pct


def _is_mutually_exclusive(state: OdyxState) -> bool:
    """Return whether the user's bet has legs that cannot all win."""
    return bool((state.get("portfolio_assessment") or {}).get("mutually_exclusive"))


def _user_odds(state: OdyxState) -> float | None:
    """Return the user's odds for the analyzed selection.

    The odds of a bet with several legs are for all of them together. Multiplied by the
    probability of one leg, they would make almost every such bet look like great value.
    """
    bet = state.get("bet_context") or {}
    return None if bet.get("legs") else bet.get("user_odds")


def _assess(state: OdyxState) -> RiskAssessment:
    """Apply the rules to the state. The reasoning says that there was no LLM."""
    baseline = state.get("quant_baseline")
    movement = state.get("movement_analysis")
    appetite = resolve_appetite(state.get("user_profile"))
    recommendation, confidence, ev_pct = _compute_risk(
        prob=float(baseline["selection_prob"]) if baseline else 0.5,
        best_odds=best_current_price(state.get("odds_history", [])),
        movement_type=movement["type"] if movement else "none",
        movement_conf=float(movement["confidence"]) if movement else 0.0,
        user_odds=_user_odds(state),
        appetite=appetite,
    )
    reasoning = LLM_UNAVAILABLE
    if _is_mutually_exclusive(state):
        recommendation = "TRAP_PASS"
        reasoning = MUTUALLY_EXCLUSIVE + reasoning
    return RiskAssessment(
        recommendation=recommendation,
        confidence=confidence,
        ev_pct=ev_pct,
        reasoning=reasoning,
        appetite=appetite,
    )


def _describe_appetite(appetite: Appetite) -> str:
    min_ev_pct, min_conf = thresholds_for(appetite)
    return "\n".join(
        [
            "## Applied risk appetite",
            f"appetite={appetite}",
            f"thresholds: min_ev_pct={min_ev_pct} (VALUE requires EV strictly above this), "
            f"min_conf={min_conf} (and movement confidence strictly above this)",
            "The recommended_decision below was computed using these thresholds. Your job is to "
            "explain it, not to decide again.",
        ]
    )


def _describe_bet(state: OdyxState) -> list[str]:
    """Return what is special about a bet with several legs."""
    blocks = []
    if _is_mutually_exclusive(state):
        blocks.append(
            "## Override note\n"
            "This bet contains mutually exclusive selections and cannot be placed together. "
            "The recommendation has been forced to TRAP_PASS. Explain why."
        )
    if (state.get("bet_context") or {}).get("legs"):
        blocks.append(
            "## Bet with several legs\n"
            "The decision covers only the selection below, at the best current price. The bet as "
            "a whole was not judged."
        )
    return blocks


def _build_context(state: OdyxState, assessment: RiskAssessment) -> str:
    baseline = state.get("quant_baseline") or {}
    return "\n\n".join(
        [
            *_describe_bet(state),
            _describe_appetite(assessment.appetite or "balanced"),
            f"Match: {match_label(state)}",
            f"Selection: {state['selection']}",
            to_json(
                {
                    "recommended_decision": assessment.recommendation,
                    "confidence": assessment.confidence,
                    "ev_pct": assessment.ev_pct,
                    "estimated_probability": baseline.get("selection_prob"),
                    "best_current_odds": best_current_price(state.get("odds_history", [])),
                    "user_odds": _user_odds(state),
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
        f"{assessment.recommendation} conf={assessment.confidence:.2f} "
        f"ev={assessment.ev_pct:+.2f}% appetite={assessment.appetite}"
    )
    exclusive = _is_mutually_exclusive(state)
    if exclusive:
        summary += " mutually_exclusive=True"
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
    reasoning = explained.reasoning
    if exclusive:
        reasoning = (MUTUALLY_EXCLUSIVE + reasoning)[:MAX_REASONING_LENGTH]
    assessment = assessment.model_copy(
        update={"reasoning": reasoning, "risk_notes": explained.risk_notes}
    )
    return NodeResult({"risk_assessment": assessment.model_dump()}, summary)
