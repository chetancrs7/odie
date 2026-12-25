"""Tests for saving a bet and its assessment."""

from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import select

from app.db.models import BetContext
from app.db.session import SessionLocal
from app.services.analysis_runner import run_analysis
from app.services.bet_slip import assess_portfolio
from tests.api.test_runner_persistence import (
    GUEST,
    final_state,
    load,
    mcp,  # noqa: F401  (replaces the MCP server in every test)
    request,
    use_graph,
)

pytestmark = pytest.mark.db


@pytest.mark.parametrize("legs", [None, [{"selection": "1x2_away"}]], ids=["single", "multi"])
async def test_bet_and_assessment_are_saved(
    monkeypatch: pytest.MonkeyPatch,
    seeded_match: dict[str, Any],
    legs: list[dict[str, Any]] | None,
) -> None:
    bet = {
        "user_odds": 1.90,
        "stake": 10,
        "bet_type": "multi" if legs else "single",
        "legs": legs,
    }
    assessment = assess_portfolio(
        **{**bet, "legs": legs or []},  # type: ignore[arg-type]
        selection="1x2_home",
        best_odds=1.98,
        prob=0.55,
        appetite="balanced",
        bankroll_band="small",
        max_exposure_pct=0.02,
    )
    use_graph(monkeypatch, final_state(portfolio_assessment=assessment))

    # The seeded match deletes its analyses, and with them the bets, after the test.
    result = await run_analysis(GUEST, request(seeded_match, bet_context=bet))

    with SessionLocal() as session:
        query = select(BetContext).filter_by(analysis_id=UUID(result.analysis_id))
        saved = session.scalars(query).one()
    assert (saved.selection, float(saved.user_odds)) == ("1x2_home", 1.9)
    assert (saved.bet_type, saved.legs) == (bet["bet_type"], legs)
    assert load(result.analysis_id).report_json["meta"]["portfolio_assessment"] == assessment


async def test_without_a_bet_there_is_no_assessment(
    monkeypatch: pytest.MonkeyPatch, seeded_match: dict[str, Any]
) -> None:
    use_graph(monkeypatch, final_state())
    result = await run_analysis(GUEST, request(seeded_match))
    assert load(result.analysis_id).report_json["meta"]["portfolio_assessment"] is None
