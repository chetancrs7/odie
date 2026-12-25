"""Tests for the board refresh and its alerts. The analyses and the ingestion are faked."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, select

from app.api.v1.schemas import AnalyzeRequest, InternalRefreshBoardResponse
from app.core.auth import Principal
from app.core.config import get_settings
from app.db.models import Analysis, Match, Notification, OddsTick, UserProfile, WatchlistItem
from app.db.session import SessionLocal
from app.services import board_refresh
from app.services.analysis_runner import AnalysisResult, AnalysisRunError
from tests.api.conftest import (
    insert_analysis,
    seeded_match,  # noqa: F401
    set_created_at,
    signed_in_principal,  # noqa: F401
)

pytestmark = pytest.mark.db

USER = "test-user-profile-1"


class FakeRunner:
    """Saves an analysis with the given verdict, like the real one."""

    def __init__(self) -> None:
        self.verdict = "VALUE"
        self.error: Exception | None = None
        self.errors: list[str] = []
        self.calls: list[tuple[Principal, AnalyzeRequest]] = []

    async def __call__(self, principal: Principal, payload: AnalyzeRequest) -> AnalysisResult:
        self.calls.append((principal, payload))
        if self.error:
            raise self.error
        analysis_id = insert_analysis(
            str(payload.match_id),
            principal.subject,
            market=payload.selection,
            verdict=self.verdict,
        )
        return AnalysisResult(
            analysis_id=analysis_id,
            share_token=uuid4().hex,
            verdict=self.verdict,
            confidence=0.8,
            ev_pct=3.2,
            report={},
            errors=self.errors,
        )

    def markets(self, match_id: str) -> list[str]:
        return [call.selection for _, call in self.calls if str(call.match_id) == match_id]


@pytest.fixture
def runner(monkeypatch: pytest.MonkeyPatch) -> FakeRunner:
    fake = FakeRunner()
    monkeypatch.setattr(board_refresh, "run_analysis", fake)
    settings = get_settings()
    for name in type(settings).model_fields:
        if name.startswith(("board_refresh_", "watchlist_")):
            monkeypatch.setattr(settings, name, type(settings).model_fields[name].default)
    return fake


@pytest.fixture
def match_id(
    seeded_match: dict[str, Any],  # noqa: F811
    signed_in_principal: Principal,  # noqa: F811
    runner: FakeRunner,
) -> Iterator[str]:
    """A match with odds of 2.000 -> 1.950, and a user with a profile.

    Other matches in the database start later than the window of these tests, or are analyzed by
    the fake, too. Their analyses are removed.
    """
    with SessionLocal() as session:
        session.add(UserProfile(user_id=USER))
        session.commit()
    yield seeded_match["match_id"]
    others = {call.match_id for _, call in runner.calls}
    if others:
        with SessionLocal() as session:
            session.execute(
                delete(Analysis).where(
                    Analysis.match_id.in_(others),
                    Analysis.user_id == "system",
                    Analysis.report_json["summary"].astext == "The price is too high.",
                )
            )
            session.commit()


def watch(match_id: str, market: str = "1x2_home", **fields: Any) -> int:
    item = WatchlistItem(
        user_id=USER, match_id=UUID(match_id), market=market, threshold_pct=Decimal("0.02")
    )
    for name, value in fields.items():
        setattr(item, name, value)
    with SessionLocal() as session:
        session.add(item)
        session.commit()
        return item.id


def notifications() -> list[Notification]:
    with SessionLocal() as session:
        query = select(Notification).filter_by(user_id=USER).order_by(Notification.id)
        return list(session.scalars(query))


def notified_at(item_id: int) -> datetime | None:
    with SessionLocal() as session:
        return session.get_one(WatchlistItem, item_id).last_notified_at


def add_price(match_id: str, price: str, moment: datetime) -> None:
    """Both bookmakers change to this price."""
    with SessionLocal() as session:
        for bookmaker in ("Pinnacle", "Bet365"):
            session.add(
                OddsTick(
                    match_id=UUID(match_id),
                    market="1x2_home",
                    bookmaker=bookmaker,
                    price=Decimal(price),
                    timestamp=moment,
                )
            )
        session.commit()


def insert_previous(match_id: str, verdict: str, hours: float = 2) -> str:
    analysis_id = insert_analysis(match_id, "system", verdict=verdict)
    set_created_at(analysis_id, datetime.now(UTC) - timedelta(hours=hours))
    return analysis_id


async def refresh(**fields: Any) -> dict[str, Any]:
    # The seeded match starts in 6 hours.
    options = {"window_hours": 7, "max_matches": 50, "skip_ingest": True, **fields}
    return await board_refresh.refresh_board(**options)


# --- Which markets ---
async def test_no_matches(match_id: str, runner: FakeRunner) -> None:
    summary = await refresh(now_iso="2100-01-01T00:00:00+00:00")
    assert (summary["matches_found"], summary["analyses_created"]) == (0, 0)
    assert runner.calls == summary["errors"] == []


async def test_default_market(match_id: str, runner: FakeRunner) -> None:
    summary = await refresh()

    assert runner.markets(match_id) == ["1x2_home"]
    [payload] = [call for _, call in runner.calls if str(call.match_id) == match_id]
    assert (payload.depth_mode, payload.bet_context, payload.user_claim) == ("deep", None, None)
    assert {principal.subject for principal, _ in runner.calls} == {"system"}
    assert summary["matches_found"] == summary["matches_analyzed"] == len(runner.calls)
    # Exactly the fields of the response
    assert set(summary) == set(InternalRefreshBoardResponse.model_fields)
    InternalRefreshBoardResponse.model_validate(summary)


async def test_watched_markets(match_id: str, runner: FakeRunner) -> None:
    watch(match_id, "ou25_over")
    watch(match_id)
    summary = await refresh()
    assert runner.markets(match_id) == ["1x2_home", "ou25_over"]
    assert summary["analyses_created"] == summary["matches_analyzed"] + 1


async def test_watched_matches_come_first(match_id: str, runner: FakeRunner) -> None:
    earlier = uuid4()
    with SessionLocal() as session:
        session.add(
            Match(
                id=earlier,
                external_id=f"test:{earlier.hex}",
                league="EPL",
                home_team="A",
                away_team="B",
                kickoff_utc=datetime.now(UTC) - timedelta(minutes=30),
            )
        )
        session.commit()
    try:
        watch(match_id)
        summary = await refresh(max_matches=1)
        assert [str(call.match_id) for _, call in runner.calls] == [match_id]
        assert summary["matches_found"] >= 2
        assert summary["matches_analyzed"] == 1
    finally:
        with SessionLocal() as session:
            session.execute(delete(Match).where(Match.id == earlier))
            session.commit()


async def test_fresh_analyses_are_not_repeated(match_id: str, runner: FakeRunner) -> None:
    insert_previous(match_id, "WAIT", hours=0.4)
    # Someone's own analysis does not count.
    watch(match_id, "1x2_draw")
    insert_analysis(match_id, USER, market="1x2_draw")

    summary = await refresh()

    assert runner.markets(match_id) == ["1x2_draw"]
    assert summary["skipped_fresh"] == 1


# --- Alerts ---
async def test_verdict_alert(match_id: str, runner: FakeRunner) -> None:
    insert_previous(match_id, "NO_SIGNAL", hours=5)
    insert_previous(match_id, "WAIT")
    # The odds moved by more than the threshold as well, but one alert is enough.
    item_id = watch(match_id)
    runner.verdict = "TRAP_PASS"

    summary = await refresh()

    [row] = notifications()
    assert (row.type, row.read) == ("verdict_change", False)
    analysis_id, share_token = row.payload["analysis_id"], row.payload["share_token"]
    assert analysis_id and share_token
    assert row.payload == {
        "watchlist_id": item_id,
        "match_id": match_id,
        "match_label": "Test Home vs Test Away",
        "league": "EPL",
        "market": "1x2_home",
        "prev_verdict": "WAIT",
        "new_verdict": "TRAP_PASS",
        "confidence": 0.8,
        "ev_pct": 3.2,
        "analysis_id": analysis_id,
        "share_token": share_token,
    }
    assert notified_at(item_id) is not None
    assert summary["alerts_fired"] == summary["notifications_inserted"] == 1


async def test_movement_alert(match_id: str, runner: FakeRunner) -> None:
    item_id = watch(match_id)
    await refresh()

    [row] = notifications()
    assert row.type == "watchlist_move"
    names = ("movement_pct", "threshold_pct", "opening_price", "current_price")
    assert [row.payload[name] for name in names] == [-2.5, 0.02, "2.000", "1.950"]
    assert notified_at(item_id) is not None


@pytest.mark.parametrize(
    ("previous", "fields", "expected"),
    [
        ("VALUE", {"threshold_pct": Decimal("0.10")}, []),
        # The threshold itself is enough.
        ("VALUE", {"threshold_pct": Decimal("0.025")}, ["watchlist_move"]),
        ("VALUE", {"threshold_pct": Decimal("0.026")}, []),
        ("WAIT", {"threshold_pct": Decimal("0.10"), "alert_on_verdict": False}, []),
        ("WAIT", {"alert_on_verdict": False}, ["watchlist_move"]),
    ],
)
async def test_alert_rules(
    match_id: str, runner: FakeRunner, previous: str, fields: dict[str, Any], expected: list[str]
) -> None:
    insert_previous(match_id, previous)
    watch(match_id, **fields)
    await refresh()
    assert [row.type for row in notifications()] == expected


async def test_failed_steps_still_change_the_verdict(match_id: str, runner: FakeRunner) -> None:
    insert_previous(match_id, "VALUE")
    watch(match_id)
    runner.verdict, runner.errors = "NO_SIGNAL", ["quant: secret detail"]

    summary = await refresh()

    assert [row.type for row in notifications()] == ["verdict_change"]
    [error] = [text for text in summary["errors"] if match_id in text]
    assert "has 1 error(s)" in error and "secret" not in error


@pytest.mark.parametrize(("minutes", "expected"), [(5, 0), (61, 1)])
async def test_cooldown(match_id: str, runner: FakeRunner, minutes: int, expected: int) -> None:
    insert_previous(match_id, "WAIT")
    watch(match_id, last_notified_at=datetime.now(UTC) - timedelta(minutes=minutes))
    await refresh()
    assert len(notifications()) == expected


@pytest.mark.parametrize("deleted", [False, True], ids=["kept", "deleted"])
async def test_movement_alert_repeats_after_a_further_move(
    match_id: str, runner: FakeRunner, deleted: bool
) -> None:
    now = datetime.now(UTC)

    async def alerts_after(hours: int) -> int:
        moment = now + timedelta(hours=hours)
        summary = await refresh(now_iso=moment.isoformat())
        return int(summary["alerts_fired"])

    watch(match_id)
    assert await alerts_after(0) == 1
    if deleted:
        # Deleting the notification must not bring the alert back.
        with SessionLocal() as session:
            session.execute(delete(Notification).where(Notification.user_id == USER))
            session.commit()
    assert await alerts_after(1) == 0
    # 1.5% since the alert is not enough, 2.6% is.
    add_price(match_id, "1.920", now + timedelta(minutes=70))
    assert await alerts_after(2) == 0
    add_price(match_id, "1.900", now + timedelta(minutes=130))
    assert await alerts_after(3) == 1
    assert notifications()[-1].payload["current_price"] == "1.900"
    # Back near the opening price, so there is nothing to report.
    add_price(match_id, "1.990", now + timedelta(minutes=190))
    assert await alerts_after(4) == 0


async def test_verdict_alert_does_not_hide_a_later_movement_alert(
    match_id: str, runner: FakeRunner
) -> None:
    insert_previous(match_id, "WAIT")
    watch(match_id)
    await refresh()
    later = datetime.now(UTC) + timedelta(hours=2)
    await refresh(now_iso=later.isoformat())
    assert [row.type for row in notifications()] == ["verdict_change", "watchlist_move"]


# --- Failures ---
async def test_failed_analyses(match_id: str, runner: FakeRunner) -> None:
    watch(match_id)
    for error, text in (
        (AnalysisRunError("boom"), "AnalysisRunError: boom"),
        (RuntimeError("secret"), "RuntimeError"),
    ):
        runner.error = error
        summary = await refresh()
        assert summary["analyses_created"] == 0
        assert summary["matches_analyzed"] >= 1
        [message] = [entry for entry in summary["errors"] if match_id in entry]
        assert message == f"analysis failed for match={match_id} market=1x2_home: {text}"
    assert notifications() == []


async def test_failed_alerts(
    monkeypatch: pytest.MonkeyPatch, match_id: str, runner: FakeRunner
) -> None:
    def fail(*args: Any) -> int:
        raise ValueError("secret")

    monkeypatch.setattr(board_refresh, "_send_alerts", fail)
    summary = await refresh()
    assert summary["analyses_created"] == len(runner.calls)
    assert summary["alerts_fired"] == 0
    assert f"alerts failed for match={match_id} market=1x2_home: ValueError" in summary["errors"]


async def test_ingestion(
    monkeypatch: pytest.MonkeyPatch, match_id: str, runner: FakeRunner
) -> None:
    calls = []

    def ingest(session: Any, force_synthetic: bool) -> dict[str, Any]:
        calls.append(force_synthetic)
        if not force_synthetic:
            raise RuntimeError("secret")
        return {"mode": "synthetic", "written": 0}

    monkeypatch.setattr(board_refresh, "ingest_to_postgres", ingest)
    await refresh()
    assert calls == []
    summary = await refresh(skip_ingest=False, force_synthetic=True)
    assert summary["ingested"] == {"mode": "synthetic", "written": 0}

    # Without new odds, the stored ones are analyzed.
    later = datetime.now(UTC) + timedelta(hours=1)
    summary = await refresh(skip_ingest=False, now_iso=later.isoformat())
    assert (summary["ingested"], summary["errors"]) == (None, ["ingest failed: RuntimeError"])
    assert summary["analyses_created"] >= 1


async def test_database_failure(monkeypatch: pytest.MonkeyPatch, runner: FakeRunner) -> None:
    def fail(*args: Any) -> Any:
        raise ConnectionError("secret")

    monkeypatch.setattr(board_refresh, "_find_matches", fail)
    summary = await refresh()
    assert summary["errors"] == ["loading matches failed: ConnectionError"]
