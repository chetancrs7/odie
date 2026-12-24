"""Estimate the probabilities with the quant model. No LLM."""

import asyncio
from functools import lru_cache
from typing import Any, cast

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.agents.nodes._base import NodeResult, describe_error, node
from app.agents.odds import implied_probability, raw_implied
from app.agents.schemas import QuantInputRef
from app.agents.state import MatchInfo, OdyxState, market_group_of, selection_direction
from app.db.models import TeamForm
from app.db.session import SessionLocal
from app.services.quant_features import LEAGUE_CODES
from app.services.quant_model import QuantInput, QuantModel

# The quant model covers 1X2 only. Other markets use these neutral values.
NEUTRAL_1X2 = {"home_prob": 0.333, "draw_prob": 0.333, "away_prob": 0.333, "favorite": None}
NO_MODEL = {"is_fallback": True, "model_version": None}


@lru_cache
def _get_model() -> QuantModel:
    """Return the model, loaded once per process."""
    return QuantModel.load_default()


def _fetch_form(teams: list[str]) -> dict[str, dict[str, Any]]:
    """Return the team_form rows of the given teams, in the shape that QuantInput expects."""
    with SessionLocal() as session:
        rows = session.scalars(select(TeamForm).where(TeamForm.team_name.in_(teams))).all()
        return {
            row.team_name: QuantInputRef(
                form_5=float(row.last_5_points_avg),
                goals_for_5=float(row.goals_for_5_avg),
                goals_against_5=float(row.goals_against_5_avg),
                rest_days=row.rest_days,
            ).model_dump()
            for row in rows
        }


def _predict(
    match: MatchInfo, form: dict[str, dict[str, Any]], odds_implied: tuple[float, ...]
) -> dict[str, Any]:
    """Return the model's 1X2 probabilities. The model itself never raises."""
    result = _get_model().predict(
        QuantInput(
            home_team=match["home_team"],
            away_team=match["away_team"],
            league_code=LEAGUE_CODES.get(match["league"], 0),
            kickoff_iso=match["kickoff_iso"],
            home_form=form.get(match["home_team"]),
            away_form=form.get(match["away_team"]),
            odds_implied=cast(tuple[float, float, float], odds_implied),
            best_odds=None,
        )
    )
    return {
        "home_prob": result.home_prob,
        "draw_prob": result.draw_prob,
        "away_prob": result.away_prob,
        "favorite": result.favorite,
        "is_fallback": result.is_fallback,
        "model_version": result.model_version,
    }


@node("quant", fallback={"quant_baseline": None})
async def run(state: OdyxState) -> NodeResult:
    selection = state["selection"]
    ticks = state.get("market_context_ticks", [])
    match = state.get("match_info")
    odds_implied = raw_implied(ticks, selection)
    market_prob = round(implied_probability(ticks, selection), 4)

    # Without the odds of all three outcomes the model would guess, and a guess set against
    # a real price looks like value. The price's own probability does not.
    if market_group_of(selection) != "1x2" or match is None or odds_implied is None:
        baseline = {**NEUTRAL_1X2, "selection_prob": market_prob, **NO_MODEL}
        return NodeResult(
            {"quant_baseline": baseline}, f"market odds only (sel={selection} → {market_prob:.2f})"
        )

    errors = []
    form: dict[str, dict[str, Any]] = {}
    teams = [match["home_team"], match["away_team"]]
    try:
        form = await asyncio.to_thread(_fetch_form, teams)
    except SQLAlchemyError as error:
        errors.append(f"team form not loaded, {describe_error(error)}")

    prediction = await asyncio.to_thread(_predict, match, form, odds_implied)
    selection_prob = prediction[f"{selection_direction(selection)}_prob"]
    summary = (
        f"home {prediction['home_prob']:.2f}, draw {prediction['draw_prob']:.2f}, "
        f"away {prediction['away_prob']:.2f} (sel={selection} → {selection_prob:.2f}), "
        f"form for {len(form)}/2 teams"
    )
    if prediction["is_fallback"]:
        summary = f"fallback: {summary}"
    return NodeResult(
        {"quant_baseline": {**prediction, "selection_prob": selection_prob}}, summary, errors
    )
