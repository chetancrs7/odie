"""Tests for the schema, pgvector queries, constraints and seed data."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import (
    ALL_MODELS,
    Analysis,
    Match,
    NewsItem,
    OddsTick,
    Precedent,
    UserProfile,
    WatchlistItem,
)
from app.db.session import SessionLocal
from app.services.embeddings import embed_batch

pytestmark = pytest.mark.db

EXPECTED_TABLES = {
    "matches",
    "odds_ticks",
    "news_items",
    "precedents",
    "analyses",
    "user_profiles",
    "watchlist",
    "bet_contexts",
    "user_claims",
    "user_estimates",
    "feedback",
    "notifications",
    "team_form",
}


def is_seeded() -> bool:
    """Return whether the configured database already holds matches."""
    try:
        with SessionLocal() as session:
            return bool(session.scalar(select(func.count()).select_from(Match)))
    except SQLAlchemyError:
        return False


seeded = is_seeded()


def add_match(session: Session) -> Match:
    """Insert a match for rows that need a foreign key."""
    match = Match(
        external_id="test:match",
        league="EPL",
        home_team="Arsenal",
        away_team="Chelsea",
        kickoff_utc=datetime(2030, 1, 1, 15, 0, tzinfo=UTC),
    )
    session.add(match)
    session.commit()
    return match


def test_tables_exist(db_session: Session) -> None:
    tables = db_session.scalars(
        text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")
    )

    assert set(tables) >= EXPECTED_TABLES
    assert {model.__tablename__ for model in ALL_MODELS} == EXPECTED_TABLES


def test_vector_extension_installed(db_session: Session) -> None:
    rows = db_session.execute(
        text("SELECT extname FROM pg_extension WHERE extname = 'vector'")
    ).all()

    assert len(rows) == 1


def test_hnsw_indexes_exist(db_session: Session) -> None:
    rows = db_session.execute(
        text("SELECT tablename, indexdef FROM pg_indexes WHERE indexdef LIKE '%USING hnsw%'")
    ).all()

    assert {row.tablename for row in rows} == {"news_items", "precedents"}
    for row in rows:
        assert "vector_cosine_ops" in row.indexdef
        assert "m='16'" in row.indexdef
        assert "ef_construction='64'" in row.indexdef


def test_insert_and_query_match(db_session: Session) -> None:
    match_id = add_match(db_session).id
    db_session.expunge_all()  # force a real read instead of the cached object

    match = db_session.scalars(select(Match).where(Match.external_id == "test:match")).one()

    assert match.id == match_id
    assert (match.league, match.home_team, match.away_team) == ("EPL", "Arsenal", "Chelsea")
    assert match.kickoff_utc == datetime(2030, 1, 1, 15, 0, tzinfo=UTC)
    assert match.status == "scheduled"
    assert match.created_at.tzinfo is not None


def test_vector_cosine_query(db_session: Session) -> None:
    summaries = ["test: sharp home move", "test: public over hype", "test: late injury news"]
    embeddings = embed_batch(summaries, fast=True)
    for summary, embedding in zip(summaries, embeddings, strict=True):
        db_session.add(Precedent(movement_type="sharp", summary=summary, embedding=embedding))
    db_session.commit()

    distance = Precedent.embedding.cosine_distance(embeddings[1])
    nearest = db_session.execute(
        select(Precedent.summary, distance.label("distance")).order_by(distance).limit(1)
    ).one()

    assert nearest.summary == summaries[1]
    assert nearest.distance < 0.01


@pytest.mark.skipif(not seeded, reason="database is not seeded")
def test_seed_counts(db_session: Session) -> None:
    def count(model: type[Base]) -> int:
        return db_session.scalar(select(func.count()).select_from(model)) or 0

    assert count(Match) >= 50
    assert count(OddsTick) >= 400
    assert count(NewsItem) >= 100
    assert count(Precedent) >= 150


def test_user_profile_defaults(db_session: Session) -> None:
    db_session.add(UserProfile(user_id="test-user"))
    db_session.commit()
    db_session.expunge_all()

    profile = db_session.get_one(UserProfile, "test-user")

    assert profile.risk_appetite == "balanced"
    assert profile.max_exposure_pct == Decimal("0.020")
    assert profile.books == []
    assert profile.leagues == []


def test_watchlist_unique_constraint(db_session: Session) -> None:
    match_id = add_match(db_session).id
    db_session.add(UserProfile(user_id="test-user"))
    db_session.flush()
    db_session.add(WatchlistItem(user_id="test-user", match_id=match_id, market="1x2_home"))
    db_session.commit()

    db_session.add(WatchlistItem(user_id="test-user", match_id=match_id, market="1x2_home"))
    with pytest.raises(IntegrityError, match="uq_watchlist_user_match_market"):
        db_session.commit()


def test_share_token_unique(db_session: Session) -> None:
    match_id = add_match(db_session).id

    def add_analysis() -> None:
        db_session.add(
            Analysis(
                match_id=match_id,
                market="1x2_home",
                verdict="WAIT",
                report_json={},
                share_token="test-token",
            )
        )

    add_analysis()
    db_session.commit()

    add_analysis()
    with pytest.raises(IntegrityError, match="uq_analyses_share_token"):
        db_session.commit()
