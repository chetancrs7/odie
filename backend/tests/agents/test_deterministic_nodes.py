"""Tests for the calculations and the nodes that use no LLM."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.agents.nodes import (
    claim_analyst,
    data_hunter,
    load_user_context,
    no_signal,
    portfolio_risk,
    quant,
)
from app.agents.nodes.risk_manager import _compute_risk
from app.agents.odds import (
    best_current_price,
    implied_probability,
    measure_movement,
    raw_implied,
)
from app.agents.state import OdyxState, new_state
from app.db.models import Match, NewsItem, OddsTick, UserProfile
from app.services.quant_model import QuantModel
from tests.agents.samples import MATCH_ID, make_data, make_ticks
from tests.test_quant_model import MODEL_PATH


def unreachable(*_: Any) -> None:
    raise OperationalError("SELECT 1", {}, Exception("connection refused"))


@pytest.mark.parametrize(("odds", "ev_pct"), [(1.90, 4.5), (1.70, -6.5)])
def test_expected_value(odds: float, ev_pct: float) -> None:
    assert _compute_risk(0.55, odds, "sharp", 0.7)[2] == pytest.approx(ev_pct)


@pytest.mark.parametrize(
    ("prob", "odds", "movement_type", "conf", "expected"),
    [
        (0.55, 1.90, "none", 0.9, "NO_SIGNAL"),
        (0.55, 1.90, "sharp", 0.39, "NO_SIGNAL"),
        (0.55, 1.90, "trap", 0.8, "TRAP_PASS"),
        (0.515, 2.00, "sharp", 0.7, "VALUE"),
        (0.5025, 2.00, "sharp", 0.7, "WAIT"),
        # A trap is never a reason to wait.
        (0.5025, 2.00, "trap", 0.5, "TRAP_PASS"),
        (0.45, 2.00, "sharp", 0.9, "TRAP_PASS"),
        # Good value on an uncertain movement is not enough.
        (0.55, 1.90, "sharp", 0.5, "TRAP_PASS"),
    ],
)
def test_recommendation_rules(
    prob: float, odds: float, movement_type: str, conf: float, expected: str
) -> None:
    assert _compute_risk(prob, odds, movement_type, conf)[0] == expected


def test_confidence_formula() -> None:
    # 0.6 * 0.8 + 0.4 * 3 / 5
    assert _compute_risk(0.515, 2.0, "sharp", 0.8)[1:] == (0.72, 3.0)
    assert _compute_risk(0.9, 2.0, "sharp", 1.0)[1] == 1.0


def test_odds_used_for_expected_value() -> None:
    assert _compute_risk(0.5, 2.0, "sharp", 0.7, user_odds=1.8)[2] == -10
    # Without any price the fair one is used.
    assert _compute_risk(0.5, None, "sharp", 0.7)[2] == 0


def test_movement_is_measured_per_bookmaker() -> None:
    ticks = make_ticks([2.0, 1.9, 2.1]) + make_ticks([1.8, 1.78], bookmaker="Bet365")
    movement = measure_movement(ticks)
    assert movement is not None
    assert movement.bookmaker == "Pinnacle"
    assert movement.movement_pct == pytest.approx(0.2 / 1.9)
    assert (movement.opening_price, movement.current_price) == (2.0, 2.1)
    assert movement.n_ticks == 5
    assert measure_movement([]) is None


def test_best_price_ignores_prices_that_are_gone() -> None:
    ticks = make_ticks([2.4, 2.0]) + make_ticks([1.9, 2.05], bookmaker="Bet365")
    assert best_current_price(ticks) == 2.05
    assert best_current_price([]) is None


def test_implied_probability() -> None:
    ticks = make_data([2.0, 1.9])["market_context_ticks"]
    implied = raw_implied(ticks, "1x2_home")
    assert implied == pytest.approx((1 / 1.9, 1 / 3.6, 1 / 4.2))
    assert implied_probability(ticks, "1x2_home") == pytest.approx(1 / 1.9 / sum(implied or ()))
    # One side only: the margin stays in. No price at all: a coin flip.
    assert raw_implied(make_ticks([2.0]), "1x2_home") is None
    assert implied_probability(make_ticks([2.0]), "1x2_home") == 0.5
    assert implied_probability([], "ou25_over") == 0.5


async def test_no_signal_with_minimal_state() -> None:
    result = await no_signal.run(OdyxState())
    report = result["final_report"]
    assert report["verdict"] == "NO_SIGNAL"
    assert report["confidence"] == 0
    assert report["summary"] == "Insufficient data to analyze."
    assert result["trace"][0]["node"] == "no_signal"
    assert "errors" not in result


async def test_no_signal_reasons() -> None:
    flat = OdyxState(odds_history=make_ticks([2.01, 2.0]), errors=[])
    report = (await no_signal.run(flat))["final_report"]
    assert report["summary"] == "Line movement below threshold (< 2%)."
    assert "0.5%" in report["narrative"]
    failed = OdyxState(errors=["data_hunter: DataError: match not found"], match_info=None)
    assert (await no_signal.run(failed))["final_report"]["summary"] == "Upstream error."


async def test_stubs() -> None:
    bet = {"selection": "1x2_home", "user_odds": 1.9, "stake": 10}
    portfolio = (await portfolio_risk.run(OdyxState(bet_context=bet)))["portfolio_assessment"]
    assert portfolio["status"] == "not_implemented"
    assert portfolio["user_odds"] == 1.9
    claim = (await claim_analyst.run(OdyxState(user_claim="striker out")))["claim_analysis"]
    assert claim["status"] == "not_implemented"
    assert claim["claim_text"] == "striker out"


async def test_guest_needs_no_database(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(load_user_context, "_fetch_profile", unreachable)
    result = await load_user_context.run(OdyxState(user_id=None))
    assert result["user_profile"] is None
    assert result["trace"][0]["summary"] == "guest"


async def test_unreachable_database_is_recorded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(load_user_context, "_fetch_profile", unreachable)
    state = OdyxState(user_id="u1", trace=[{"node": "earlier"}], errors=["earlier"])
    result = await load_user_context.run(state)
    assert result["user_profile"] is None
    assert result["errors"][0] == "earlier"
    assert "OperationalError" in result["errors"][1]
    assert [entry["node"] for entry in result["trace"]] == ["earlier", "load_user_context"]
    # The state that was passed in stays as it was.
    assert state["errors"] == ["earlier"]


async def test_data_hunter_rejects_bad_input() -> None:
    for match_id, selection in (("not-a-uuid", "1x2_home"), (MATCH_ID, "corners_over")):
        result = await data_hunter.run(new_state(match_id, selection))
        assert result["odds_history"] == []
        assert result["trace"][0]["status"] == "error"
        assert len(result["errors"]) == 1


@pytest.fixture
def quant_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(quant, "_get_model", lambda: QuantModel(str(MODEL_PATH)))
    monkeypatch.setattr(quant, "_fetch_form", lambda teams: {})


async def test_quant_uses_the_model_for_1x2(quant_model: None) -> None:
    state = new_state(MATCH_ID, "1x2_away")
    state.update(make_data([2.0, 1.9]))  # type: ignore[typeddict-item]
    baseline = (await quant.run(state))["quant_baseline"]
    assert not baseline["is_fallback"]
    assert baseline["selection_prob"] == baseline["away_prob"]
    assert baseline["home_prob"] + baseline["draw_prob"] + baseline["away_prob"] == pytest.approx(
        1, abs=2e-4
    )


async def test_quant_uses_the_odds_for_other_markets(quant_model: None) -> None:
    state = new_state(MATCH_ID, "ou25_over")
    state.update(make_data([2.0]))  # type: ignore[typeddict-item]
    state["market_context_ticks"] = [
        *make_ticks([1.8], "ou25_over"),
        *make_ticks([2.2], "ou25_under"),
    ]
    baseline = (await quant.run(state))["quant_baseline"]
    assert baseline["selection_prob"] == pytest.approx(0.55)
    assert baseline["home_prob"] == 0.333
    assert baseline["is_fallback"]


async def test_quant_does_not_invent_value_when_prices_are_missing(quant_model: None) -> None:
    state = new_state(MATCH_ID, "1x2_home")
    state.update(make_data([5.0]))  # type: ignore[typeddict-item]
    state["market_context_ticks"] = make_ticks([5.0])
    baseline = (await quant.run(state))["quant_baseline"]
    assert _compute_risk(baseline["selection_prob"], 5.0, "sharp", 0.9)[0] == "WAIT"


async def test_quant_continues_without_team_form(
    quant_model: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(quant, "_fetch_form", unreachable)
    state = new_state(MATCH_ID, "1x2_home")
    state.update(make_data([2.0, 1.9]))  # type: ignore[typeddict-item]
    result = await quant.run(state)
    assert not result["quant_baseline"]["is_fallback"]
    assert "team form not loaded" in result["errors"][0]


@pytest.mark.db
async def test_database_queries(db_session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    """Run the real queries on rows that are rolled back afterwards."""
    now = datetime(2025, 3, 15, 10, tzinfo=UTC)
    match = Match(
        external_id="test:graph",
        league="EPL",
        home_team="Arsenal",
        away_team="Chelsea",
        kickoff_utc=now + timedelta(hours=5),
    )
    db_session.add(match)
    db_session.flush()
    for market, price, minutes in (
        ("1x2_home", 1.9, 30),
        ("1x2_home", 2.0, 0),
        ("1x2_away", 4.2, 0),
        ("ou25_over", 1.8, 0),
    ):
        timestamp = now + timedelta(minutes=minutes)
        db_session.add(
            OddsTick(
                match_id=match.id, market=market, bookmaker="B", price=price, timestamp=timestamp
            )
        )
    for age in range(12):
        db_session.add(
            NewsItem(
                match_id=match.id,
                source="s",
                title=f"story {age}",
                body="b",
                published_at=now - timedelta(hours=age),
            )
        )
    db_session.add(UserProfile(user_id="graph-test", risk_appetite="aggressive"))
    db_session.commit()

    def session_on_test_connection() -> Session:
        return Session(bind=db_session.connection(), join_transaction_mode="create_savepoint")

    monkeypatch.setattr(data_hunter, "SessionLocal", session_on_test_connection)
    monkeypatch.setattr(load_user_context, "SessionLocal", session_on_test_connection)

    data = data_hunter._fetch_from_db(str(match.id), "1x2_home")
    assert [tick["price"] for tick in data["odds_history"]] == ["2.000", "1.900"]
    assert {tick["market"] for tick in data["market_context_ticks"]} == {"1x2_home", "1x2_away"}
    assert [item["title"] for item in data["news_items"]] == [f"story {n}" for n in range(10)]
    with pytest.raises(data_hunter.DataError, match="match not found"):
        data_hunter._fetch_from_db(MATCH_ID, "1x2_home")

    assert load_user_context._fetch_profile("graph-test")["risk_appetite"] == "aggressive"
    unknown = load_user_context._fetch_profile("nobody")
    assert unknown["user_exists"] is False
    assert unknown["max_exposure_pct"] == 0.02
