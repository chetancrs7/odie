"""Tests for copying ticks from DynamoDB (LocalStack) to Postgres."""

from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Match, OddsTick
from scripts.sync_ticks_to_postgres import sync

pytestmark = [pytest.mark.aws, pytest.mark.db]


def test_sync_copies_ticks_once(
    db_session: Session, run_handler: Callable[[], dict[str, Any]]
) -> None:
    assert run_handler()["written"] == 30

    dry_run = sync(db_session, dry_run=True)
    first = sync(db_session)
    second = sync(db_session)

    # Other ticks may be in the table too, so only lower bounds are known.
    assert first["scanned"] >= 30
    assert first["ticks_inserted"] >= 30
    assert dry_run == first
    assert second["ticks_inserted"] == 0
    assert second["ticks_skipped"] == second["scanned"]

    match = db_session.scalars(
        select(Match).where(Match.external_id == "odds_api:synthetic-2025-03-15-0")
    ).one()
    assert match.status == "finished"
    ticks = select(func.count()).select_from(OddsTick).where(OddsTick.match_id == match.id)
    assert db_session.scalar(ticks) == 10
