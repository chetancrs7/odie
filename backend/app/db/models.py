"""SQLAlchemy models for every Odie table.

Migrations are written by hand. After changing a model, add a matching migration and
run `uv run alembic check` to confirm that the two agree.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.services.embeddings import EMBEDDING_DIM


class Match(Base):
    """A football fixture."""

    __tablename__ = "matches"
    __table_args__ = (
        UniqueConstraint("external_id", name="uq_matches_external_id"),
        Index("ix_matches_league_kickoff_utc", "league", "kickoff_utc"),
        Index("ix_matches_kickoff_utc", "kickoff_utc"),
        Index("ix_matches_status", "status"),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    # Provider-prefixed ID, e.g. "odds_api:abc123"
    external_id: Mapped[str] = mapped_column(String(64))
    league: Mapped[str] = mapped_column(String(64))
    home_team: Mapped[str] = mapped_column(String(128))
    away_team: Mapped[str] = mapped_column(String(128))
    kickoff_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # scheduled | live | finished | postponed
    status: Mapped[str] = mapped_column(String(32), server_default="scheduled")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class OddsTick(Base):
    """One bookmaker price for one market at one moment."""

    __tablename__ = "odds_ticks"
    __table_args__ = (
        UniqueConstraint(
            "match_id",
            "market",
            "bookmaker",
            "timestamp",
            name="uq_odds_ticks_match_market_bookmaker_ts",
        ),
        Index("ix_odds_ticks_match_market_timestamp", "match_id", "market", "timestamp"),
        Index(
            "ix_odds_ticks_bookmaker_match_market_timestamp",
            "bookmaker",
            "match_id",
            "market",
            "timestamp",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    match_id: Mapped[UUID] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"))
    # 1x2_home | 1x2_draw | 1x2_away | ou25_over | ou25_under | btts_yes | btts_no
    market: Mapped[str] = mapped_column(String(16))
    bookmaker: Mapped[str] = mapped_column(String(64))
    # Decimal odds, e.g. 1.900
    price: Mapped[Decimal] = mapped_column(Numeric(6, 3))
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    is_opening: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    is_closing: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class NewsItem(Base):
    """A news story, embedded for similarity search."""

    __tablename__ = "news_items"
    __table_args__ = (
        Index("ix_news_items_match_published_at", "match_id", "published_at"),
        Index(
            "ix_news_items_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    match_id: Mapped[UUID | None] = mapped_column(ForeignKey("matches.id", ondelete="SET NULL"))
    source: Mapped[str] = mapped_column(String(128))
    title: Mapped[str] = mapped_column(String(512))
    body: Mapped[str] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(String(1024))
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Precedent(Base):
    """A one-sentence description of a historical line movement, embedded for RAG."""

    __tablename__ = "precedents"
    __table_args__ = (
        Index("ix_precedents_movement_type", "movement_type"),
        Index("ix_precedents_league", "league"),
        Index(
            "ix_precedents_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    match_id: Mapped[UUID | None] = mapped_column(ForeignKey("matches.id", ondelete="SET NULL"))
    league: Mapped[str | None] = mapped_column(String(64))
    # sharp | public | news | trap | reverse | none
    movement_type: Mapped[str] = mapped_column(String(32))
    summary: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Analysis(Base):
    """A verdict and full report for one match and market."""

    __tablename__ = "analyses"
    __table_args__ = (
        UniqueConstraint("share_token", name="uq_analyses_share_token"),
        Index("ix_analyses_user_created_at", "user_id", text("created_at DESC")),
        Index("ix_analyses_match_market_created_at", "match_id", "market", text("created_at DESC")),
        Index("ix_analyses_verdict", "verdict"),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    # NULL for guests. No foreign key, because profiles are created lazily.
    user_id: Mapped[str | None] = mapped_column(String(255))
    match_id: Mapped[UUID] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"))
    market: Mapped[str] = mapped_column(String(16))
    # quick | deep
    depth_mode: Mapped[str] = mapped_column(String(16), server_default="deep")
    # VALUE | TRAP_PASS | WAIT | NO_SIGNAL
    verdict: Mapped[str] = mapped_column(String(32))
    # 0.000 to 1.000
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    # Expected value in percent, e.g. -2.10
    ev_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    report_json: Mapped[dict[str, Any]] = mapped_column(JSONB)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    # USD
    token_cost: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    # Set only for public read-only links
    share_token: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class UserProfile(Base):
    """Betting preferences of a signed-in user."""

    __tablename__ = "user_profiles"

    # The OIDC `sub` claim
    user_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    # conservative | balanced | aggressive
    risk_appetite: Mapped[str] = mapped_column(String(16), server_default="balanced")
    # small | medium | large
    bankroll_band: Mapped[str | None] = mapped_column(String(16))
    # Fraction of the bankroll: 0.020 is 2%
    max_exposure_pct: Mapped[Decimal] = mapped_column(Numeric(4, 3), server_default=text("0.020"))
    books: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("ARRAY[]::TEXT[]"))
    leagues: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("ARRAY[]::TEXT[]"))
    depth_default: Mapped[str] = mapped_column(String(16), server_default="deep")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class WatchlistItem(Base):
    """A match and market that a user wants alerts for."""

    __tablename__ = "watchlist"
    __table_args__ = (
        UniqueConstraint("user_id", "match_id", "market", name="uq_watchlist_user_match_market"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("user_profiles.user_id", ondelete="CASCADE"))
    match_id: Mapped[UUID] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"))
    market: Mapped[str] = mapped_column(String(16))
    # Fractional price move that triggers an alert: 0.050 is 5%
    threshold_pct: Mapped[Decimal] = mapped_column(Numeric(4, 3), server_default=text("0.050"))
    alert_on_verdict: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    last_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BetContext(Base):
    """The bet a user was considering when they asked for an analysis."""

    __tablename__ = "bet_contexts"
    __table_args__ = (Index("ix_bet_contexts_analysis_id", "analysis_id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    analysis_id: Mapped[UUID] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"))
    # e.g. "home", "over_2_5"
    selection: Mapped[str] = mapped_column(String(64))
    user_odds: Mapped[Decimal] = mapped_column(Numeric(6, 3))
    stake: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    # single | multi
    bet_type: Mapped[str] = mapped_column(String(16), server_default="single")
    # One entry per leg of a multi-bet
    legs: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class UserClaim(Base):
    """A user's claim about a match, checked against the odds history."""

    __tablename__ = "user_claims"
    __table_args__ = (Index("ix_user_claims_analysis_id", "analysis_id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    analysis_id: Mapped[UUID] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"))
    claim_text: Mapped[str] = mapped_column(Text)
    priced_in: Mapped[bool | None] = mapped_column(Boolean)
    # already_priced_in | partially_priced_in | not_priced_in | no_evidence
    verdict_text: Mapped[str | None] = mapped_column(String(32))
    evidence: Mapped[dict[str, Any] | list[Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class UserEstimate(Base):
    """A user's own probability estimate, kept to score their calibration."""

    __tablename__ = "user_estimates"
    __table_args__ = (
        Index("ix_user_estimates_user_created_at", "user_id", text("created_at DESC")),
        Index(
            "uq_user_estimates_analysis_user",
            "analysis_id",
            "user_id",
            unique=True,
            postgresql_where=text("user_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    analysis_id: Mapped[UUID] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"))
    user_id: Mapped[str | None] = mapped_column(String(255))
    # 0.000 to 1.000
    estimate: Mapped[Decimal] = mapped_column(Numeric(4, 3))
    # home | draw | away | over | under | yes | no
    actual_outcome: Mapped[str | None] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Feedback(Base):
    """A user's rating of an analysis."""

    __tablename__ = "feedback"
    __table_args__ = (
        Index("ix_feedback_analysis_id", "analysis_id"),
        Index("ix_feedback_user_created_at", "user_id", text("created_at DESC")),
        Index(
            "uq_feedback_analysis_user",
            "analysis_id",
            "user_id",
            unique=True,
            postgresql_where=text("user_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    analysis_id: Mapped[UUID] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"))
    user_id: Mapped[str | None] = mapped_column(String(255))
    useful: Mapped[bool | None] = mapped_column(Boolean)
    verdict_right: Mapped[bool | None] = mapped_column(Boolean)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Notification(Base):
    """An in-app notification."""

    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notifications_user_read_created_at", "user_id", "read", text("created_at DESC")),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("user_profiles.user_id", ondelete="CASCADE"))
    # watchlist_move | verdict_change
    type: Mapped[str] = mapped_column(String(32))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    read: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TeamForm(Base):
    """A team's recent results, written by the training script for the quant model."""

    __tablename__ = "team_form"
    __table_args__ = (Index("ix_team_form_league_code_team_name", "league_code", "team_name"),)

    # Spelled as on football-data.co.uk, e.g. "Man United"
    team_name: Mapped[str] = mapped_column(String(128), primary_key=True)
    # See LEAGUE_CODES in app/services/quant_features.py
    league_code: Mapped[int] = mapped_column(Integer)
    last_5_points_avg: Mapped[Decimal] = mapped_column(Numeric(4, 3))
    goals_for_5_avg: Mapped[Decimal] = mapped_column(Numeric(4, 3))
    goals_against_5_avg: Mapped[Decimal] = mapped_column(Numeric(4, 3))
    # Days between the team's two most recent matches, at most 14
    rest_days: Mapped[int] = mapped_column(Integer, server_default="7")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


ALL_MODELS: list[type[Base]] = [
    Match,
    OddsTick,
    NewsItem,
    Precedent,
    Analysis,
    UserProfile,
    WatchlistItem,
    BetContext,
    UserClaim,
    UserEstimate,
    Feedback,
    Notification,
    TeamForm,
]
