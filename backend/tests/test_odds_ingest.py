"""Tests for ingesting odds straight into Postgres."""

from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Match, OddsTick
from app.services import ingest_core
from app.services.odds_ingest import ingest_to_postgres

pytestmark = pytest.mark.db

NOW = "2025-03-15T10:00:00Z"


def ingest(session: Session, now_iso: str = NOW) -> dict[str, Any]:
    return ingest_to_postgres(session, now_iso=now_iso, force_synthetic=True)


def ticks_of_first_match(session: Session) -> list[OddsTick]:
    match_id = UUID(ingest_core.match_id_for("synthetic-2025-03-15-0"))
    query = select(OddsTick).where(OddsTick.match_id == match_id).order_by(OddsTick.timestamp)
    return list(session.scalars(query))


def test_ingest_inserts_matches_and_ticks_once(db_session: Session) -> None:
    first = ingest(db_session)
    second = ingest(db_session)

    assert first["mode"] == "synthetic"
    assert first["matches_upserted"] == 3
    assert first["ticks_inserted"] == first["opening"] == first["ticks_generated"] == 30
    assert (second["ticks_inserted"], second["ticks_skipped"]) == (0, 30)
    ticks = ticks_of_first_match(db_session)
    assert len(ticks) == 10
    assert all(tick.is_opening for tick in ticks)


def test_ingest_updates_match(db_session: Session) -> None:
    ingest(db_session)
    query = select(Match).where(Match.external_id == "odds_api:synthetic-2025-03-15-0")
    match = db_session.scalars(query).one()
    match.home_team, match.status = "Renamed", "finished"
    db_session.commit()

    ingest(db_session)
    db_session.refresh(match)

    assert match.home_team != "Renamed"
    assert match.status == "scheduled"


def test_ingest_stores_changed_price_as_non_opening(db_session: Session) -> None:
    ingest(db_session)
    changed = ticks_of_first_match(db_session)[0]
    changed.price = changed.price + 1
    db_session.commit()

    # Same day, so the synthetic prices are the original ones.
    summary = ingest(db_session, "2025-03-15T11:00:00Z")

    assert (summary["ticks_inserted"], summary["opening"]) == (1, 0)
    newest = ticks_of_first_match(db_session)[-1]
    assert (newest.market, newest.bookmaker) == (changed.market, changed.bookmaker)
    assert not newest.is_opening
