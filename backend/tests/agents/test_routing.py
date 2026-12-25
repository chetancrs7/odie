"""Tests for the routing functions."""

from typing import Any

import pytest

from app.agents.graph import (
    route_after_claim_analyst,
    route_after_data_hunter,
    route_after_line_analyst,
    route_after_portfolio_risk,
)
from app.agents.state import OdyxState
from tests.agents.samples import make_ticks

BET = {"selection": "1x2_home", "user_odds": 1.9, "stake": 10}


@pytest.mark.parametrize(
    ("prices", "depth_mode", "expected"),
    [
        ([], "deep", "no_signal"),
        ([2.0], "deep", "no_signal"),
        ([2.0, 1.95, 1.9], "deep", "quant"),
        ([2.0, 1.95, 1.9], "quick", "quick_verdict"),
        # 0.5% is below the threshold, in either mode.
        ([2.01, 2.0, 2.0], "deep", "no_signal"),
        ([2.01, 2.0, 2.0], "quick", "no_signal"),
    ],
)
def test_route_after_data_hunter(prices: list[float], depth_mode: Any, expected: str) -> None:
    state = OdyxState(odds_history=make_ticks(prices), depth_mode=depth_mode)
    assert route_after_data_hunter(state) == expected


def test_price_gap_between_bookmakers_is_not_a_movement() -> None:
    flat = make_ticks([2.0, 2.0]) + make_ticks([1.9, 1.9], bookmaker="Bet365")
    assert route_after_data_hunter(OdyxState(odds_history=flat)) == "no_signal"
    moved = make_ticks([2.0, 2.0]) + make_ticks([1.9, 1.8], bookmaker="Bet365")
    assert route_after_data_hunter(OdyxState(odds_history=moved)) == "quant"


@pytest.mark.parametrize(
    ("claim", "bet", "expected"),
    [
        ("striker out", None, "claim_analyst"),
        (None, BET, "portfolio_risk"),
        (None, None, "risk_manager"),
        ("striker out", BET, "claim_analyst"),
    ],
)
def test_route_after_line_analyst(claim: str | None, bet: dict | None, expected: str) -> None:
    assert route_after_line_analyst(OdyxState(user_claim=claim, bet_context=bet)) == expected


@pytest.mark.parametrize(
    ("prices", "depth_mode", "expected"),
    [
        ([2.01, 2.0, 2.0], "deep", "claim_analyst"),
        ([2.01, 2.0, 2.0], "quick", "no_signal"),
        # One tick does not show whether the odds moved.
        ([2.0], "deep", "no_signal"),
        ([], "deep", "no_signal"),
        ([2.0, 1.95, 1.9], "deep", "quant"),
    ],
)
def test_claim_on_a_flat_line(prices: list[float], depth_mode: Any, expected: str) -> None:
    state = OdyxState(
        odds_history=make_ticks(prices), depth_mode=depth_mode, user_claim="striker out"
    )
    assert route_after_data_hunter(state) == expected


def test_route_after_claim_analyst() -> None:
    moved, flat = make_ticks([2.0, 1.9]), make_ticks([2.0, 2.0])
    with_bet = OdyxState(bet_context=BET, odds_history=moved)
    assert route_after_claim_analyst(with_bet) == "portfolio_risk"
    assert route_after_claim_analyst(OdyxState(odds_history=moved)) == "risk_manager"
    assert route_after_claim_analyst(OdyxState(bet_context=BET, odds_history=flat)) == "no_signal"


def test_route_after_portfolio_risk() -> None:
    assert route_after_portfolio_risk(OdyxState()) == "risk_manager"
