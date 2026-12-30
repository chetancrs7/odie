"""Tests for the report that readers of a share link get. No database."""

import copy
import json
from typing import Any

import pytest

from app.services.bet_slip import assess_portfolio
from app.services.share_view import public_report

PRICE_FIELDS = ("status", "user_odds", "best_odds", "value_lost_pct", "ev_pct", "ev_best_pct")
PRIVATE_FIELDS = {
    "bankroll_band",
    "current_stake_pct",
    "kelly_fraction",
    "kelly_fraction_raw",
    "over_exposure",
    "suggested_stake",
    "suggested_stake_amount",
    "suggested_stake_pct",
}


def assess(**fields: Any) -> dict[str, Any]:
    bet: dict[str, Any] = {
        "selection": "1x2_home",
        "user_odds": 2.1,
        "best_odds": 2.2,
        "prob": 0.55,
        "stake": 100,
        "bet_type": "single",
        "legs": [],
        "appetite": "balanced",
        "bankroll_band": "medium",
        "max_exposure_pct": 0.02,
    }
    return assess_portfolio(**{**bet, **fields})


def report_with(assessment: Any, **texts: Any) -> dict[str, Any]:
    return {"verdict": "VALUE", **texts, "meta": {"errors": [], "portfolio_assessment": assessment}}


@pytest.mark.parametrize(
    "bet",
    [
        {},  # stake above the maximum
        {"stake": 5},  # suggested stake in the summary
        {"bankroll_band": None},  # note about the missing bankroll
        {"prob": 0.3},  # note that no stake is suggested
    ],
)
def test_private_details_are_removed_and_prices_stay(bet: dict[str, Any]) -> None:
    assessment = assess(**bet)
    assert assessment.keys() >= PRIVATE_FIELDS
    report = report_with(assessment)
    before = copy.deepcopy(report)

    public = public_report(report)["meta"]["portfolio_assessment"]

    assert not PRIVATE_FIELDS & public.keys()
    text = json.dumps(public).lower()
    assert not [word for word in ("stake", "bankroll", "kelly", "exposure") if word in text]
    assert {name: public[name] for name in PRICE_FIELDS} == {
        name: assessment[name] for name in PRICE_FIELDS
    }
    assert public["summary"].startswith("At odds of 2.10, EV is")
    assert report == before


def test_links_between_selections_stay() -> None:
    assessment = assess(bet_type="multi", legs=[{"selection": "1x2_away"}, {"selection": "x"}])

    public = public_report(report_with(assessment))["meta"]["portfolio_assessment"]

    assert public["mutually_exclusive"] is True
    for name in ("correlation_flags", "notes", "summary", "legs_count"):
        assert public[name] == assessment[name]


def test_texts_of_the_report_lose_only_the_private_sentences() -> None:
    report = report_with(
        assess(),
        summary="The price is good. Bet approx. 2% of your bankroll.",
        narrative=(
            "## What happened\n\nThe odds fell to 1.90. They may fall further.\n\n"
            "## Verdict\n\nAt your 2.10, EV is +15.5%. A stake of approx. 2% fits. It is value.\n\n"
            "Half Kelly gives 7%.\n\nThis is analytical output, not betting advice."
        ),
        bull_case=["Early move"],
        risk_notes=["Your stake is 10% of your bankroll.", "Few bookmakers"],
    )

    public = public_report(report)

    assert public["summary"] == "The price is good."
    assert public["narrative"] == (
        "## What happened\n\nThe odds fell to 1.90. They may fall further.\n\n"
        "## Verdict\n\nAt your 2.10, EV is +15.5%. It is value.\n\n"
        "This is analytical output, not betting advice."
    )
    assert public["bull_case"] == ["Early move"]
    assert public["risk_notes"] == ["Few bookmakers"]


def test_trace_does_not_say_that_the_stake_is_too_high() -> None:
    report = report_with(assess())
    other = {"node": "synthesizer", "summary": "VALUE"}
    report["meta"]["trace"] = [
        {"node": "portfolio_risk", "summary": "status=ok ev=+15.50% over_exposure=True"},
        other,
    ]

    trace = public_report(report)["meta"]["trace"]

    assert trace == [{"node": "portfolio_risk", "summary": "status=ok ev=+15.50%"}, other]


@pytest.mark.parametrize(
    "report",
    [
        {"narrative": "A high-stakes match."},
        {"narrative": "A high-stakes match.", "meta": {"errors": []}},
        report_with(None, narrative="A high-stakes match."),
    ],
)
def test_report_without_an_assessment_is_unchanged(report: dict[str, Any]) -> None:
    assert public_report(report) == report
