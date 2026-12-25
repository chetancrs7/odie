"""Tests for the node that assesses the user's bet."""

from typing import Any

import pytest

from app.agents.nodes import portfolio_risk
from app.agents.state import OdyxState, new_state
from tests.agents.samples import MATCH_ID, make_ticks

PROFILE = {"risk_appetite": "conservative", "bankroll_band": "small", "max_exposure_pct": 0.02}


async def assess(
    bet: dict[str, Any] | None, **fields: Any
) -> tuple[dict[str, Any], dict[str, Any], OdyxState]:
    """Run the node and return the assessment, its trace entry and the state update."""
    state = new_state(MATCH_ID, "1x2_home", bet_context=bet)
    state["odds_history"] = make_ticks([2.0, 1.95]) + make_ticks([1.9], bookmaker="Bet365")
    state["quant_baseline"] = {"selection_prob": 0.55}
    state["user_profile"] = PROFILE
    state.update(fields)  # type: ignore[typeddict-item]
    update = await portfolio_risk.run(state)
    return update["portfolio_assessment"], update["trace"][-1], update  # type: ignore[return-value]


def bet(**fields: Any) -> dict[str, Any]:
    return {"selection": "1x2_home", "user_odds": 1.90, "stake": 10, **fields}


async def test_single_bet() -> None:
    assessment, entry, update = await assess(bet())

    assert (assessment["status"], assessment["ev_pct"]) == ("ok", 4.5)
    # 2.00 was Pinnacle's older price.
    assert assessment["best_odds"] == 1.95
    assert (assessment["appetite"], assessment["kelly_fraction"]) == ("conservative", 0.0125)
    assert entry["summary"] == "status=ok ev=+4.50% value_lost=2.6% over_exposure=True"
    assert entry["status"] == "ok"
    assert "errors" not in update


async def test_guest_gets_the_defaults() -> None:
    assessment, _, _ = await assess(bet(), user_profile=None)

    assert (assessment["appetite"], assessment["bankroll_band"]) == ("balanced", None)
    assert assessment["suggested_stake_pct"] == 0.02


async def test_no_bet() -> None:
    assessment, entry, _ = await assess(None)

    assert assessment["status"] == "skipped"
    assert entry["summary"] == "skipped (no bet_context)"


async def test_correlated_legs() -> None:
    legs = [{"selection": "btts_yes"}]
    assessment, entry, _ = await assess(bet(bet_type="multi", legs=legs))

    assert (assessment["status"], assessment["ev_pct"]) == ("multi_partial", None)
    assert entry["summary"] == "status=multi_partial 1 correlations"


async def test_mutually_exclusive_legs() -> None:
    legs = [
        {"selection": "1x2_away"},
        {"selection": "1x2_draw", "match_id": "00000000-0000-0000-0000-000000000002"},
    ]
    assessment, entry, _ = await assess(bet(bet_type="multi", legs=legs))

    assert assessment["mutually_exclusive"] is True
    # Only the leg of this match counts.
    assert len(assessment["correlation_flags"]) == 1
    assert "mutually_exclusive=True" in entry["summary"]


@pytest.mark.parametrize("baseline", [None, {}, {"selection_prob": None}])
async def test_no_probability(baseline: dict[str, Any] | None) -> None:
    assessment, entry, _ = await assess(bet(), quant_baseline=baseline)

    assert (assessment["status"], assessment["ev_pct"]) == ("ok", None)
    assert entry["status"] == "ok"


async def test_no_ticks() -> None:
    assessment, _, _ = await assess(bet(), odds_history=[])
    assert (assessment["best_odds"], assessment["ev_pct"]) == (None, 4.5)


@pytest.mark.parametrize(
    "bad",
    [{"selection": "1x2_home"}, bet(user_odds="abc"), bet(stake="much"), bet(legs=5)],
    ids=["no odds", "text as odds", "text as stake", "number as legs"],
)
async def test_bad_input_does_not_raise(bad: dict[str, Any]) -> None:
    assessment, entry, update = await assess(bad)

    assert assessment["status"] == "error"
    assert assessment["summary"] == "Portfolio assessment failed."
    assert assessment["notes"]
    assert entry["status"] == "error"
    assert update["errors"][0].startswith("portfolio_risk: ")
