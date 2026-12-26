"""Fixtures for the API tests. Nothing here uses the network, Groq or a real MCP server."""

from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import delete, update

from app.api.v1.schemas import AnalyzeRequest
from app.core.auth import Principal, get_current_principal
from app.core.config import get_settings
from app.core.rate_limit import reset_all
from app.db.models import Analysis, Match, NewsItem, OddsTick, UserProfile
from app.db.session import SessionLocal
from app.mcp_server.client import _reset_for_testing
from app.services.analysis_runner import AnalysisResult, Emit

REPORT = {
    "verdict": "VALUE",
    "confidence": 0.72,
    "ev_pct": 3.4,
    "summary": "The price is too high.",
    "narrative": "## What happened\n\nThe odds fell.",
    "bull_case": ["Early move"],
    "bear_case": ["Few bookmakers"],
    "risk_notes": [],
    "citations": [],
}


@pytest.fixture(autouse=True)
def clean_state(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Start every test with unused rate limits and the default settings."""
    settings = get_settings()
    for name in type(settings).model_fields:
        if name.startswith(("rate_limit_", "guardrails_", "trusted_proxy_")):
            monkeypatch.setattr(settings, name, type(settings).model_fields[name].default)
    monkeypatch.setattr(settings, "app_env", "local")
    monkeypatch.setattr(settings, "dev_auth_bypass_user", None)
    reset_all()
    _reset_for_testing()
    yield
    reset_all()
    _reset_for_testing()


@pytest.fixture
def app() -> Iterator[FastAPI]:
    # Imported late, so that the settings above are in place.
    from app.main import app

    yield app
    app.dependency_overrides.clear()


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest.fixture
def signed_in_principal(db_available: None) -> Iterator[Principal]:
    """A signed-in user, whose profile is removed after the test."""
    yield Principal(
        subject="test-user-profile-1", is_guest=False, roles=["user"], token_type="oidc"
    )
    with SessionLocal() as session:
        # Also deletes the watchlist and the notifications.
        session.execute(delete(UserProfile).where(UserProfile.user_id.like("test-user-profile-%")))
        session.commit()


@pytest.fixture
def as_user(app: FastAPI, signed_in_principal: Principal) -> Principal:
    """Make every request come from the signed-in user. The app fixture undoes it."""
    app.dependency_overrides[get_current_principal] = lambda: signed_in_principal
    return signed_in_principal


async def new_guest(client: httpx.AsyncClient) -> tuple[dict[str, str], str]:
    """Return the headers and the subject of a new guest."""
    body = (await client.post("/api/v1/guest-token")).json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["subject"]


@pytest.fixture
async def guest_headers(client: httpx.AsyncClient) -> dict[str, str]:
    return (await new_guest(client))[0]


@pytest.fixture
def seeded_match(db_available: None) -> Iterator[dict[str, Any]]:
    """Insert a match in 6 hours with 5 ticks and a news item, and remove everything later.

    Really committed, because the API reads through sessions of its own.
    """
    now = datetime.now(UTC)
    match_id = uuid4()
    prices = [
        ("1x2_home", "Pinnacle", "2.000", 5),
        ("1x2_home", "Pinnacle", "1.900", 2),
        ("1x2_home", "Bet365", "1.950", 1),
        ("1x2_draw", "Pinnacle", "3.400", 4),
        ("1x2_away", "Pinnacle", "4.100", 3),
    ]
    with SessionLocal() as session:
        session.add(
            Match(
                id=match_id,
                external_id=f"test:{match_id.hex}",
                league="EPL",
                home_team="Test Home",
                away_team="Test Away",
                kickoff_utc=now + timedelta(hours=6),
            )
        )
        session.flush()
        for market, bookmaker, price, hours in prices:
            session.add(
                OddsTick(
                    match_id=match_id,
                    market=market,
                    bookmaker=bookmaker,
                    price=Decimal(price),
                    timestamp=now - timedelta(hours=hours),
                    is_opening=price == "2.000",
                )
            )
        session.add(
            NewsItem(match_id=match_id, source="Test", title="News", body="Text", published_at=now)
        )
        session.commit()
    yield {"match_id": str(match_id), "kickoff": now + timedelta(hours=6)}
    with SessionLocal() as session:
        session.execute(delete(NewsItem).where(NewsItem.match_id == match_id))
        # Also deletes the ticks, and analyses with their bets and claims.
        session.execute(delete(Match).where(Match.id == match_id))
        session.commit()


def insert_analysis(match_id: str, user_id: str | None, **fields: Any) -> str:
    """Save an analysis directly and return its ID. It goes away with its match."""
    analysis = Analysis(
        id=uuid4(),
        match_id=UUID(match_id),
        user_id=user_id,
        market="1x2_home",
        verdict="VALUE",
        confidence=Decimal("0.72"),
        ev_pct=Decimal("3.4"),
        report_json={**REPORT, "meta": {"errors": ["a warning"], "is_placeholder": False}},
        share_token=uuid4().hex,
    )
    for name, value in fields.items():
        setattr(analysis, name, value)
    with SessionLocal() as session:
        session.add(analysis)
        session.commit()
        return str(analysis.id)


def set_created_at(analysis_id: str, moment: datetime) -> None:
    with SessionLocal() as session:
        session.execute(
            update(Analysis).where(Analysis.id == UUID(analysis_id)).values(created_at=moment)
        )
        session.commit()


@dataclass
class FakeRunner:
    """Stands in for run_analysis. Emits `events`, then raises `error` or returns a result."""

    events: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    error: Exception | None = None
    calls: list[tuple[Principal, AnalyzeRequest]] = field(default_factory=list)

    async def __call__(
        self, principal: Principal, payload: AnalyzeRequest, emit: Emit | None = None
    ) -> AnalysisResult:
        self.calls.append((principal, payload))
        if emit:
            for name, data in self.events:
                await emit(name, data)
        if self.error:
            raise self.error
        return AnalysisResult(
            analysis_id=str(uuid4()),
            share_token=uuid4().hex,
            verdict="VALUE",
            confidence=0.72,
            ev_pct=3.4,
            report=REPORT,
        )


@pytest.fixture
def fake_runner(monkeypatch: pytest.MonkeyPatch) -> FakeRunner:
    runner = FakeRunner()
    monkeypatch.setattr("app.api.v1.routes.analyze.run_analysis", runner)
    return runner
