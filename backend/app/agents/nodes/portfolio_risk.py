"""Assess the user's own bet: price, stake size and correlated legs. No LLM."""

from typing import Any, cast

from app.agents.nodes._base import NodeResult, describe_error, node
from app.agents.nodes.risk_manager import resolve_appetite
from app.agents.schemas import PortfolioAssessment
from app.agents.state import OdyxState
from app.services.bet_slip import (
    BANKROLL_BAND_REPRESENTATIVE,
    assess_portfolio,
    current_best_odds,
)

# The default of user_profiles.max_exposure_pct, for guests
DEFAULT_MAX_EXPOSURE_PCT = 0.02


def _assess(state: OdyxState, bet: dict[str, Any]) -> PortfolioAssessment:
    user_odds = float(bet.get("user_odds") or 0)
    if user_odds <= 1:
        raise ValueError("user_odds must be above 1")
    stake = bet.get("stake")
    profile = state.get("user_profile") or {}
    band = profile.get("bankroll_band")
    assessment = assess_portfolio(
        selection=state["selection"],
        user_odds=user_odds,
        best_odds=current_best_odds(cast(list[dict[str, Any]], state.get("odds_history") or [])),
        prob=(state.get("quant_baseline") or {}).get("selection_prob"),
        stake=None if stake is None else float(stake),
        bet_type=bet.get("bet_type") or "single",
        legs=bet.get("legs") or [],
        appetite=resolve_appetite(profile),
        bankroll_band=band if band in BANKROLL_BAND_REPRESENTATIVE else None,
        max_exposure_pct=float(profile.get("max_exposure_pct") or DEFAULT_MAX_EXPOSURE_PCT),
        match_id=state.get("match_id"),
    )
    return PortfolioAssessment.model_validate(assessment)


def _trace_summary(assessment: PortfolioAssessment) -> str:
    parts = [f"status={assessment.status}"]
    if assessment.ev_pct is not None:
        parts.append(f"ev={assessment.ev_pct:+.2f}%")
    if assessment.value_lost_pct is not None:
        parts.append(f"value_lost={assessment.value_lost_pct:.1f}%")
    if assessment.correlation_flags:
        parts.append(f"{len(assessment.correlation_flags)} correlations")
    if assessment.over_exposure:
        parts.append("over_exposure=True")
    if assessment.mutually_exclusive:
        parts.append("mutually_exclusive=True")
    return " ".join(parts)


@node("portfolio_risk", fallback={"portfolio_assessment": None})
async def run(state: OdyxState) -> NodeResult:
    errors: list[str] = []
    bet = state.get("bet_context")
    if not bet:
        # The routing only comes here with a bet, so this is just a safeguard.
        skipped = PortfolioAssessment(status="skipped").model_dump()
        return NodeResult({"portfolio_assessment": skipped}, "skipped (no bet_context)")
    try:
        assessment = _assess(state, bet)
    except Exception as error:
        errors.append(describe_error(error))
        assessment = PortfolioAssessment(
            status="error", notes=errors[:], summary="Portfolio assessment failed."
        )
    return NodeResult(
        {"portfolio_assessment": assessment.model_dump()}, _trace_summary(assessment), errors
    )
