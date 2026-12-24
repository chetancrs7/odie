"""Tests for the vector searches of the MCP server on a real database."""

import random
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import Match, NewsItem, Precedent
from app.mcp_server import server
from app.services.embeddings import EMBEDDING_DIM, embed_text

pytestmark = pytest.mark.db

NOW = datetime(2025, 3, 15, 9, tzinfo=UTC)
# Not real leagues, so that seeded news cannot appear in the results.
LEAGUE, OTHER_LEAGUE = "Test League", "Other Test League"


@pytest.fixture
def session(db_session: Session, monkeypatch: pytest.MonkeyPatch) -> Session:
    """Let the tools read uncommitted rows, in fast mode and with a fresh canary."""
    monkeypatch.setattr(get_settings(), "embedding_fast", True)
    monkeypatch.setattr(server, "_canary_checked", False)
    monkeypatch.setattr(server, "_canary_warned", False)

    def session_on_test_connection() -> Session:
        return Session(bind=db_session.connection(), join_transaction_mode="create_savepoint")

    monkeypatch.setattr(server, "SessionLocal", session_on_test_connection)
    return db_session


@pytest.fixture
def match_ids(session: Session) -> list[str]:
    """Insert one match per league: two stories about the first, one about the second."""
    ids = []
    for league, titles in ((LEAGUE, ["injury striker", "new coach"]), (OTHER_LEAGUE, ["transfer"])):
        match = Match(
            external_id=f"test:{league}",
            league=league,
            home_team="A",
            away_team="B",
            kickoff_utc=NOW,
        )
        session.add(match)
        session.flush()
        ids.append(str(match.id))
        for title in titles:
            session.add(
                NewsItem(
                    match_id=match.id,
                    source="BBC Sport",
                    title=title,
                    body=title.ljust(600, "."),
                    published_at=NOW,
                    embedding=embed_text(title, fast=True),
                )
            )
    session.commit()
    return ids


def titles(**filters: Any) -> list[str]:
    return [item["title"] for item in server.search_news("injury striker", k=5, **filters)]


def test_search_news_by_league(match_ids: list[str]) -> None:
    results = server.search_news("injury striker", k=5, league=LEAGUE)
    assert [item["title"] for item in results] == ["injury striker", "new coach"]
    best = results[0]
    assert best["similarity"] == pytest.approx(1)
    assert best["match_id"] == match_ids[0]
    assert len(best["body"]) == 500
    assert best["published_at_iso"] == "2025-03-15T09:00:00+00:00"


def test_search_news_by_match(match_ids: list[str]) -> None:
    assert titles(match_id=match_ids[1]) == ["transfer"]
    assert titles(league=LEAGUE, exclude_match_id=match_ids[0]) == []
    assert titles(league=OTHER_LEAGUE, exclude_match_id=match_ids[0]) == ["transfer"]


def test_excluding_a_match_keeps_news_without_one(session: Session, match_ids: list[str]) -> None:
    vector = embed_text("injury striker", fast=True)
    session.add(NewsItem(source="s", title="general", body="b", published_at=NOW, embedding=vector))
    session.commit()
    assert "general" in titles(exclude_match_id=match_ids[0])
    # Its league is unknown.
    assert "general" not in titles(league=LEAGUE)


def test_search_news_by_time(match_ids: list[str]) -> None:
    assert titles(league=LEAGUE, since_iso="2025-03-15T09:00:00Z") != []
    assert titles(league=LEAGUE, since_iso="2025-03-15T09:00:01") == []
    with pytest.raises(ValueError, match="invalid since_iso: yesterday"):
        titles(since_iso="yesterday")


def test_search_news_with_empty_query() -> None:
    assert server.search_news("  ") == []


def test_filters_apply_beyond_the_index_limit(session: Session, match_ids: list[str]) -> None:
    """The vector index alone stops after about 40 rows."""
    session.add_all(
        NewsItem(
            match_id=match_ids[1],
            source="s",
            title="closer",
            body="b",
            published_at=NOW,
            embedding=embed_text("injury striker", fast=True),
        )
        for _ in range(300)
    )
    session.commit()
    session.connection().exec_driver_sql("SET LOCAL enable_seqscan = off")
    session.connection().exec_driver_sql("SET LOCAL enable_sort = off")
    assert len(titles(match_id=match_ids[0])) == 2


def add_precedent(session: Session, summary: str, embedding: list[float] | None = None) -> None:
    session.add(
        Precedent(
            league=LEAGUE,
            movement_type="sharp",
            summary=summary,
            embedding=embedding or embed_text(summary, fast=True),
        )
    )
    session.commit()


def test_keyword_adds_matches_with_their_real_similarity(session: Session) -> None:
    for summary in ("home odds dropped", "odds held", "a Sharp move", "100% sharp"):
        add_precedent(session, summary)
    results = server.search_precedents("home odds dropped", k=2, league=LEAGUE, keyword="sharp")
    assert len(results) == 2
    assert results[0]["summary"] == "home odds dropped"
    assert "sharp" in results[1]["summary"].lower()
    assert results[1]["similarity"] < 0.35
    # Wildcards are ordinary characters.
    found = server.search_precedents("odds", k=2, league=LEAGUE, keyword="0% s")
    assert "100% sharp" in [item["summary"] for item in found]


def canary_warnings(capsys: pytest.CaptureFixture[str]) -> int:
    server.search_precedents("query", league=LEAGUE)
    captured = capsys.readouterr()
    assert captured.out == ""  # stdout carries the MCP protocol
    return captured.err.count("embedding mode mismatch")


def test_canary(session: Session, capsys: pytest.CaptureFixture[str]) -> None:
    session.query(Precedent).delete()
    add_precedent(session, "home odds dropped")
    assert canary_warnings(capsys) == 0
    assert server._canary_checked


def test_canary_warns_once(session: Session, capsys: pytest.CaptureFixture[str]) -> None:
    session.query(Precedent).delete()
    rng = random.Random(1)
    add_precedent(session, "home odds dropped", [rng.uniform(-1, 1) for _ in range(EMBEDDING_DIM)])
    assert canary_warnings(capsys) == 1
    assert canary_warnings(capsys) == 0
