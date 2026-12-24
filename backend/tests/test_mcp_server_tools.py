"""Tests that call the MCP tool functions directly on a real database."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import Match, NewsItem, OddsTick, Precedent, TeamForm
from app.mcp_server import server
from app.services.embeddings import embed_text

pytestmark = pytest.mark.db

NOW = datetime(2025, 3, 15, 9, tzinfo=UTC)
UNKNOWN_ID = "00000000-0000-0000-0000-000000000000"
# Not a real league, so that seeded precedents cannot appear in the results.
LEAGUE = "Test League"


@pytest.fixture
def match_id(db_session: Session, monkeypatch: pytest.MonkeyPatch) -> str:
    """Insert one match with all its data, and let the tools read it before it is rolled back."""
    monkeypatch.setattr(get_settings(), "embedding_fast", True)
    match = Match(
        external_id="test:mcp",
        league="EPL",
        home_team="Arsenal",
        away_team="Chelsea",
        kickoff_utc=NOW + timedelta(hours=6),
    )
    db_session.add(match)
    db_session.flush()
    # Newest first, so that insertion order is not the right order.
    for market, price, minutes in (
        ("1x2_home", 1.9, 60),
        ("1x2_home", 1.95, 30),
        ("1x2_home", 2, 0),
        ("1x2_draw", 3.6, 10),
        ("1x2_away", 4.2, 20),
        ("ou25_over", 1.8, 0),
    ):
        db_session.add(
            OddsTick(
                match_id=match.id,
                market=market,
                bookmaker="Pinnacle",
                price=price,
                timestamp=NOW + timedelta(minutes=minutes),
                is_opening=minutes == 0,
            )
        )
    for title, hours in (("older", 5), ("newer", 1)):
        db_session.add(
            NewsItem(
                match_id=match.id,
                source="BBC Sport",
                title=title,
                body="b",
                published_at=NOW - timedelta(hours=hours),
            )
        )
    for summary, movement_type, embedded in (
        ("home odds dropped", "sharp", True),
        ("late injury news", "news", True),
        ("no embedding", "news", False),
    ):
        db_session.add(
            Precedent(
                league=LEAGUE,
                movement_type=movement_type,
                summary=summary,
                embedding=embed_text(summary, fast=True) if embedded else None,
            )
        )
    db_session.add(
        TeamForm(
            team_name="Test United",
            league_code=0,
            last_5_points_avg=2,
            goals_for_5_avg=1.6,
            goals_against_5_avg=0.9,
            rest_days=6,
        )
    )
    db_session.commit()

    def session_on_test_connection() -> Session:
        return Session(bind=db_session.connection(), join_transaction_mode="create_savepoint")

    monkeypatch.setattr(server, "SessionLocal", session_on_test_connection)
    return str(match.id)


def test_get_match_info(match_id: str) -> None:
    assert server.get_match_info(match_id) == {
        "id": match_id,
        "external_id": "test:mcp",
        "league": "EPL",
        "home_team": "Arsenal",
        "away_team": "Chelsea",
        "kickoff_iso": "2025-03-15T15:00:00+00:00",
        "status": "scheduled",
    }


def test_get_match_info_rejects_bad_ids(match_id: str) -> None:
    with pytest.raises(ValueError, match="invalid match_id: nope"):
        server.get_match_info("nope")
    with pytest.raises(ValueError, match=f"match {UNKNOWN_ID} not found"):
        server.get_match_info(UNKNOWN_ID)


def test_get_odds_history(match_id: str) -> None:
    ticks = server.get_odds_history(match_id, "1x2_home")
    assert [tick["price"] for tick in ticks] == ["2.000", "1.950", "1.900"]
    assert ticks[0] == {
        "market": "1x2_home",
        "bookmaker": "Pinnacle",
        "price": "2.000",
        "timestamp_iso": "2025-03-15T09:00:00+00:00",
        "is_opening": True,
        "is_closing": False,
    }
    assert server.get_odds_history(UNKNOWN_ID, "1x2_home") == []


def test_limit_keeps_the_newest_ticks(match_id: str) -> None:
    ticks = server.get_odds_history(match_id, "1x2_home", limit=2)
    assert [tick["price"] for tick in ticks] == ["1.950", "1.900"]


def test_get_market_context_ticks(match_id: str) -> None:
    ticks = server.get_market_context_ticks(match_id, "1x2")
    assert {tick["market"] for tick in ticks} == {"1x2_home", "1x2_draw", "1x2_away"}
    times = [tick["timestamp_iso"] for tick in ticks]
    assert times == sorted(times)
    with pytest.raises(ValueError, match="unknown market_group"):
        server.get_market_context_ticks(match_id, "corners")


def test_get_team_news(match_id: str) -> None:
    items = server.get_team_news(match_id)
    assert [item["title"] for item in items] == ["newer", "older"]
    assert items[0]["url"] is None
    assert items[0]["published_at_iso"] == "2025-03-15T08:00:00+00:00"


def test_get_team_form(match_id: str) -> None:
    assert server.get_team_form("Test United", 0) == {
        "found": True,
        "team_name": "Test United",
        "league_code": 0,
        "form_5": 2.0,
        "goals_for_5": 1.6,
        "goals_against_5": 0.9,
        "rest_days": 6,
    }
    missing = {"found": False, "team_name": "Test United", "league_code": 1}
    assert server.get_team_form("Test United", 1) == missing


def test_search_precedents(match_id: str, capsys: pytest.CaptureFixture[str]) -> None:
    results = server.search_precedents("home odds dropped", league=LEAGUE)
    # The row without an embedding is left out.
    assert [item["summary"] for item in results] == ["home odds dropped", "late injury news"]
    assert results[0]["similarity"] == pytest.approx(1)
    assert results[0]["similarity"] > results[1]["similarity"]
    assert capsys.readouterr().err == ""

    news = server.search_precedents("home odds dropped", movement_type="news", league=LEAGUE)
    assert [item["summary"] for item in news] == ["late injury news"]
    captured = capsys.readouterr()
    assert "low max similarity" in captured.err
    # stdout carries the MCP protocol.
    assert captured.out == ""

    assert len(server.search_precedents("home odds dropped", k=1, league=LEAGUE)) == 1
    assert server.search_precedents("  ") == []


def test_results_are_json(match_id: str) -> None:
    json.dumps(
        [
            server.get_match_info(match_id),
            server.get_odds_history(match_id, "1x2_home"),
            server.get_team_news(match_id),
            server.get_team_form("Test United", 0),
            server.search_precedents("home odds dropped", league=LEAGUE),
        ]
    )
