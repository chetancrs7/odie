"""Production ingestion: writes odds straight to Postgres, without DynamoDB or Lambda."""

import time
from collections.abc import Iterable
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.models import Match, OddsTick
from app.services import ingest_core

FINISHED_AFTER = timedelta(hours=2)
# Keeps each INSERT well below Postgres's limit of 65,535 parameters.
INSERT_BATCH_SIZE = 1000


def upsert_matches(session: Session, items: Iterable[dict[str, Any]], now: datetime) -> int:
    """Insert or update the match behind each tick item, and return how many there are.

    When several items describe one match, the last one wins.
    """
    rows = {}
    for item in items:
        kickoff = ingest_core.parse_ts(item["kickoff_iso"])
        rows[item["external_id"]] = {
            "id": UUID(item["match_id"]),
            "external_id": item["external_id"],
            "league": item["league"],
            "home_team": item["home_team"],
            "away_team": item["away_team"],
            "kickoff_utc": kickoff,
            "status": "finished" if kickoff < now - FINISHED_AFTER else "scheduled",
        }
    for batch in _batches(list(rows.values())):
        statement = insert(Match).values(batch)
        updates = {
            name: statement.excluded[name]
            for name in ("league", "home_team", "away_team", "kickoff_utc", "status")
        }
        session.execute(
            statement.on_conflict_do_update(
                index_elements=[Match.external_id], set_={**updates, "updated_at": func.now()}
            )
        )
    return len(rows)


def insert_ticks(session: Session, items: Iterable[dict[str, Any]]) -> int:
    """Insert tick items, ignoring ones already stored, and return the number of new rows."""
    rows = [
        {
            "match_id": UUID(item["match_id"]),
            "market": item["market"],
            "bookmaker": item["bookmaker"],
            "price": Decimal(item["price"]),
            "timestamp": ingest_core.parse_ts(item["timestamp_iso"]),
            "is_opening": item["is_opening"],
            "is_closing": item["is_closing"],
        }
        for item in items
    ]
    inserted = 0
    for batch in _batches(rows):
        statement = (
            insert(OddsTick)
            .values(batch)
            .on_conflict_do_nothing(index_elements=["match_id", "market", "bookmaker", "timestamp"])
            .returning(OddsTick.id)
        )
        inserted += len(session.scalars(statement).all())
    return inserted


def _batches(rows: list[dict[str, Any]]) -> Iterable[list[dict[str, Any]]]:
    for start in range(0, len(rows), INSERT_BATCH_SIZE):
        yield rows[start : start + INSERT_BATCH_SIZE]


def _latest_prices(session: Session, match_ids: set[UUID]) -> dict[tuple[str, str, str], Decimal]:
    """Return the newest stored price per match, market and bookmaker."""
    rows = session.execute(
        select(OddsTick.match_id, OddsTick.market, OddsTick.bookmaker, OddsTick.price)
        .where(OddsTick.match_id.in_(match_ids))
        .ext(distinct_on(OddsTick.match_id, OddsTick.market, OddsTick.bookmaker))
        .order_by(OddsTick.match_id, OddsTick.market, OddsTick.bookmaker, OddsTick.timestamp.desc())
    )
    return {(str(row.match_id), row.market, row.bookmaker): row.price for row in rows}


def ingest_to_postgres(
    session: Session,
    now_iso: str | None = None,
    force_synthetic: bool = False,
    api_key: str | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Fetch odds and store matches and changed prices, then commit.

    Applies the same rules as the DynamoDB writer: an unchanged price is skipped, and the
    first price per match, market and bookmaker is the opening one. API failures end up in
    the summary's `errors`; database errors are raised.
    """
    started = time.perf_counter()
    settings = settings or get_settings()
    now_iso = ingest_core.normalize_ts(now_iso or ingest_core.utc_now_iso())
    now = ingest_core.parse_ts(now_iso)

    key = api_key or settings.odds_api_key.get_secret_value()
    mode, events, errors = ingest_core.fetch_events(
        api_key=None if key in ingest_core.PLACEHOLDER_KEYS else key,
        force_synthetic=force_synthetic,
        use_fallback=settings.odds_use_synthetic_fallback,
        now_iso=now_iso,
        base_url=settings.odds_api_base_url,
        sport_keys=ingest_core.split_csv(settings.odds_sport_keys),
        regions=settings.odds_regions,
        markets=settings.odds_markets,
        synthetic_match_count=settings.odds_synthetic_match_count,
    )
    ticks = ingest_core.transform_events_to_ticks(events, now_iso, settings.odds_ttl_days)

    matches_upserted = upsert_matches(session, ticks, now)
    latest = _latest_prices(session, {UUID(tick["match_id"]) for tick in ticks})
    changed = []
    for tick in ticks:
        price_key = (tick["match_id"], tick["market"], tick["bookmaker"])
        previous, price = latest.get(price_key), Decimal(tick["price"])
        if previous == price:
            continue
        kickoff = ingest_core.parse_ts(tick["kickoff_iso"])
        changed.append(
            {
                **tick,
                "is_opening": previous is None,
                "is_closing": ingest_core.is_closing_tick(kickoff, now),
            }
        )
        latest[price_key] = price
    inserted = insert_ticks(session, changed)
    session.commit()

    skipped = len(ticks) - inserted
    return {
        "mode": mode,
        "events": len(events),
        "ticks_generated": len(ticks),
        "written": inserted,
        "skipped": skipped,
        "opening": sum(tick["is_opening"] for tick in changed),
        "closing": sum(tick["is_closing"] for tick in changed),
        "duration_ms": round((time.perf_counter() - started) * 1000),
        "errors": errors,
        "matches_upserted": matches_upserted,
        "ticks_inserted": inserted,
        "ticks_skipped": skipped,
    }
