"""Tests for the single calculations of the bet slip."""

from itertools import combinations
from typing import Any

import pytest

from app.agents.odds import best_current_price
from app.agents.state import SELECTIONS, OddsTickRef, market_group_of
from app.core.config import Settings
from app.services.bet_slip import (
    BANKROLL_BAND_REPRESENTATIVE,
    KELLY_MULTIPLIERS,
    VALID_SELECTIONS,
    compute_ev_pct,
    compute_kelly_raw,
    compute_kelly_scaled,
    compute_stake_pct,
    compute_suggested_stake_amount,
    compute_suggested_stake_pct,
    compute_value_lost_pct,
    current_best_odds,
    detect_correlations,
)


def tick(bookmaker: str, price: float, hour: int) -> dict[str, Any]:
    timestamp = f"2025-03-15T{hour:02}:00:00+00:00"
    return {"bookmaker": bookmaker, "price": f"{price:.3f}", "timestamp_iso": timestamp}


@pytest.mark.parametrize(
    ("prob", "odds", "expected"), [(0.55, 1.90, 4.5), (0.55, 1.70, -6.5), (0.5, 2.0, 0)]
)
def test_ev(prob: float, odds: float, expected: float) -> None:
    assert compute_ev_pct(prob, odds) == pytest.approx(expected, abs=0.01)


def test_value_lost() -> None:
    assert compute_value_lost_pct(1.90, 1.98) == pytest.approx(4.04, abs=0.01)
    assert compute_value_lost_pct(1.90, 1.90) == 0
    # The user's odds are better than the market's.
    assert compute_value_lost_pct(1.98, 1.90) < 0


def test_kelly_raw() -> None:
    assert compute_kelly_raw(0.55, 1.90) == pytest.approx((0.55 * 0.90 - 0.45) / 0.90)
    assert compute_kelly_raw(0.40, 1.50) == 0
    assert compute_kelly_raw(0.90, 1.00) == 0


@pytest.mark.parametrize(
    ("appetite", "expected"),
    [("conservative", 0.02), ("balanced", 0.04), ("aggressive", 0.08), ("weird", 0.04)],
)
def test_kelly_scaled(appetite: str, expected: float) -> None:
    assert compute_kelly_scaled(0.08, appetite) == pytest.approx(expected)


def test_suggested_stake() -> None:
    assert compute_suggested_stake_pct(0.06, 0.02) == 0.02
    assert compute_suggested_stake_pct(0.01, 0.02) == 0.01
    assert compute_suggested_stake_amount(0.02, "small") == 4
    assert compute_suggested_stake_amount(0.02, None) is None


def test_stake_pct() -> None:
    assert compute_stake_pct(10, "small") == 0.05
    assert compute_stake_pct(10, None) is None
    assert compute_stake_pct(None, "small") is None


def test_constants_match_the_settings() -> None:
    defaults = {name: field.default for name, field in Settings.model_fields.items()}
    for appetite, multiplier in KELLY_MULTIPLIERS.items():
        assert defaults[f"kelly_{appetite}_multiplier"] == multiplier
    for band, amount in BANKROLL_BAND_REPRESENTATIVE.items():
        assert defaults[f"bankroll_{band}_representative"] == amount
    assert set(SELECTIONS) == VALID_SELECTIONS


# --- Best price ---
@pytest.mark.parametrize(
    ("ticks", "expected"),
    [
        ([], None),
        ([tick("Pinnacle", 1.90, 8), tick("Pinnacle", 1.95, 9), tick("Bet365", 1.92, 9)], 1.95),
        # 2.00 is gone, so it does not count. The order of the list does not matter.
        ([tick("Pinnacle", 1.95, 9), tick("Pinnacle", 2.00, 8)], 1.95),
        # Same bookmaker and time: the last one in the list counts.
        ([tick("Pinnacle", 2.00, 8), tick("Pinnacle", 1.90, 8)], 1.90),
    ],
    ids=["empty", "two bookmakers", "older price", "same time"],
)
def test_current_best_odds(ticks: list[OddsTickRef], expected: float | None) -> None:
    assert current_best_odds(ticks) == expected  # type: ignore[arg-type]
    # The risk manager judges the bet by the same price.
    assert best_current_price(ticks) == expected


# --- Correlation ---
@pytest.mark.parametrize(
    ("first", "second", "relation"),
    [
        ("1x2_home", "1x2_away", "mutually_exclusive"),
        ("btts_yes", "btts_no", "mutually_exclusive"),
        ("1x2_home", "ou25_over", "positive"),
        ("ou25_over", "btts_yes", "positive"),
        ("1x2_home", "btts_no", "positive"),
        ("1x2_home", "btts_yes", "negative"),
        ("ou25_under", "btts_yes", "negative"),
    ],
)
def test_correlated_pairs(first: str, second: str, relation: str) -> None:
    [flag], warnings = detect_correlations([first, second])

    assert flag["pair"] == sorted([first, second])
    assert flag["relation"] == relation
    assert flag["message"]
    assert warnings == []


def test_rules_are_complete_and_consistent() -> None:
    relations = {}
    for pair in combinations(sorted(SELECTIONS), 2):
        [flag], _ = detect_correlations(list(pair))
        relations[pair] = flag["relation"]
        same_market = market_group_of(pair[0]) == market_group_of(pair[1])
        assert (flag["relation"] == "mutually_exclusive") is same_market

    # If a selection makes one side of a market more likely, it makes the other less likely.
    for name in SELECTIONS:
        for sides in (("ou25_over", "ou25_under"), ("btts_yes", "btts_no")):
            if name not in sides:
                found = {relations[min(name, side), max(name, side)] for side in sides}
                assert found == {"positive", "negative"}


def test_unknown_selections_are_reported() -> None:
    flags, warnings = detect_correlations(["1x2_home", "weird_market", "x" * 500])

    assert flags == []
    assert warnings[0] == "Unknown selection in legs: weird_market"
    assert len(warnings[1]) < 80


def test_repeated_selections_are_flagged_once() -> None:
    flags, _ = detect_correlations(["1x2_home", "btts_yes", "1x2_home"])
    assert [flag["pair"] for flag in flags] == [["1x2_home", "btts_yes"]]
    assert detect_correlations(["1x2_home", "1x2_home"]) == ([], [])


def test_three_selections() -> None:
    selections = ["1x2_home", "ou25_over", "btts_yes"]
    flags, _ = detect_correlations(selections)
    assert len(flags) == 3
    assert detect_correlations(selections[::-1])[0] == flags
