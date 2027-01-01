"""Tests for the assessment of a whole bet."""

from typing import Any

import pytest

from app.agents.schemas import PortfolioAssessment
from app.services.bet_slip import assess_portfolio


def assess(**changes: Any) -> dict[str, Any]:
    bet = {
        "selection": "1x2_home",
        "user_odds": 1.90,
        "best_odds": 1.98,
        "prob": 0.55,
        "stake": 10,
        "bet_type": "single",
        "legs": [],
        "appetite": "balanced",
        "bankroll_band": "small",
        "max_exposure_pct": 0.02,
        **changes,
    }
    result = assess_portfolio(**bet)
    assert 0 < len(result["summary"]) < 400
    # The result has exactly the fields of the schema.
    assert PortfolioAssessment.model_validate(result).model_dump() == result
    return result


def test_single_bet() -> None:
    result = assess()

    assert (result["status"], result["appetite"], result["legs_count"]) == ("ok", "balanced", 0)
    assert (result["ev_pct"], result["ev_best_pct"], result["value_lost_pct"]) == (4.5, 8.9, 4.04)
    assert (result["kelly_fraction_raw"], result["kelly_fraction"]) == (0.05, 0.025)
    # Capped by the maximum exposure
    assert result["suggested_stake_pct"] == 0.02
    assert result["suggested_stake_amount"] == result["suggested_stake"] == 4
    assert (result["current_stake_pct"], result["over_exposure"]) == (0.05, True)
    assert result["summary"] == (
        "At odds of 1.90, EV is +4.50%. Best available is 1.98, so you're losing 4.0% of value. "
        "Stake exceeds the balanced profile's max exposure cap."
    )
    assert "5.0% of your bankroll, exceeding the 2.0% cap" in result["notes"][0]


def test_stake_within_the_cap() -> None:
    result = assess(stake=2)

    assert (result["current_stake_pct"], result["over_exposure"]) == (0.01, False)
    assert "Suggested stake: 2.00% of bankroll (balanced profile)." in result["summary"]


def test_negative_ev_gets_no_stake() -> None:
    result = assess(prob=0.40, stake=None)

    assert result["ev_pct"] == -24
    assert result["kelly_fraction"] is result["suggested_stake_pct"] is None
    assert result["notes"] == ["No stake suggested because EV is not positive at these odds."]
    assert result["summary"].endswith(
        "No stake suggested because EV is not positive at these odds."
    )


def test_without_a_probability() -> None:
    result = assess(prob=None, stake=None)

    assert result["status"] == "ok"
    assert result["ev_pct"] is result["value_lost_pct"] is result["kelly_fraction"] is None
    assert result["notes"] == ["No probability estimate available, cannot compute EV."]
    assert "could not be computed" in result["summary"]


def test_without_a_best_price() -> None:
    result = assess(best_odds=None)

    assert result["ev_pct"] == 4.5
    assert result["ev_best_pct"] is result["value_lost_pct"] is None
    assert result["summary"].endswith("No best-odds reference available.")


def test_odds_better_than_the_market() -> None:
    assert "Your odds beat the current best 1.80." in assess(best_odds=1.80)["summary"]


def test_stake_without_a_bankroll() -> None:
    result = assess(bankroll_band=None)

    assert (result["current_stake_pct"], result["over_exposure"]) == (None, False)
    assert result["suggested_stake_pct"] == 0.02
    assert result["suggested_stake_amount"] is None
    assert "no bankroll band" in result["notes"][0]


def test_appetite_scales_the_stake() -> None:
    careful = assess(appetite="conservative", max_exposure_pct=0.1)
    bold = assess(appetite="aggressive", max_exposure_pct=0.1)

    assert careful["kelly_fraction_raw"] == bold["kelly_fraction_raw"] == 0.05
    assert (careful["kelly_fraction"], bold["kelly_fraction"]) == (0.0125, 0.05)
    assert careful["suggested_stake_pct"] < bold["suggested_stake_pct"]


# --- Several legs ---
@pytest.mark.parametrize("bet_type", ["multi", "single"])
def test_legs_get_only_a_correlation_analysis(bet_type: str) -> None:
    result = assess(bet_type=bet_type, legs=[{"selection": "btts_yes"}], user_odds=3.5)

    assert (result["status"], result["legs_count"]) == ("multi_partial", 1)
    assert [flag["relation"] for flag in result["correlation_flags"]] == ["negative"]
    assert result["mutually_exclusive"] is False
    for name in ("ev_pct", "ev_best_pct", "value_lost_pct", "kelly_fraction_raw"):
        assert result[name] is None
    assert result["kelly_fraction"] is result["suggested_stake_pct"] is None
    assert result["current_stake_pct"] is None
    assert "Multi-leg bet detected" in result["notes"][-1]


def test_mutually_exclusive_legs() -> None:
    result = assess(bet_type="multi", legs=[{"selection": "1x2_away"}])

    assert (result["status"], result["mutually_exclusive"]) == ("multi_partial", True)
    assert "mutually exclusive" in result["summary"]


def test_multi_without_legs_is_a_single_bet() -> None:
    result = assess(bet_type="multi")

    assert (result["status"], result["ev_pct"]) == ("ok", 4.5)
    assert "treating as single" in result["notes"][0]


def test_legs_from_other_matches_are_not_compared() -> None:
    legs = [
        {"selection": "1x2_away", "match_id": "OTHER"},
        {"selection": "ou25_over", "match_id": "this"},
    ]
    result = assess(bet_type="multi", legs=legs, match_id="THIS")

    # An away win in another match does not exclude a home win in this one.
    assert result["mutually_exclusive"] is False
    assert [flag["pair"] for flag in result["correlation_flags"]] == [["1x2_home", "ou25_over"]]
    assert result["legs_count"] == 2
    assert result["notes"][0].startswith("1 leg(s) from other matches")


def test_strange_legs_do_not_fail() -> None:
    legs = [{}, {"team": "A"}, {"selection": ["1x2_away"]}, {"selection": "corners"}, "text"]
    result = assess(bet_type="multi", legs=legs)

    assert (result["status"], result["correlation_flags"]) == ("multi_partial", [])
    assert "Unknown selection in legs: corners" in result["notes"]
