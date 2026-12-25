"""Tests for the queries behind calibration and reliability, and for settling estimates."""

from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import Feedback, Match, UserEstimate
from app.db.session import SessionLocal
from app.services.calibration_service import (
    get_user_calibration,
    get_user_reliability,
    settle_estimates,
)
from tests.api.conftest import (
    insert_analysis,
    seeded_match,  # noqa: F401
)

pytestmark = pytest.mark.db

USER = "test-user-cal-1"
OTHER = "test-user-cal-2"


@pytest.fixture
def db(db_available: None) -> Iterator[Session]:
    with SessionLocal() as session:
        yield session


@pytest.fixture
def epl(seeded_match: dict[str, Any]) -> str:  # noqa: F811
    """A match in the EPL. It deletes its analyses, feedback and estimates after the test."""
    match_id: str = seeded_match["match_id"]
    return match_id


@pytest.fixture
def la_liga(db_available: None) -> Iterator[str]:
    match_id = uuid4()
    with SessionLocal() as session:
        session.add(
            Match(
                id=match_id,
                external_id=f"test:{match_id.hex}",
                league="La Liga",
                home_team="Test Home 2",
                away_team="Test Away 2",
                kickoff_utc=datetime.now(UTC),
            )
        )
        session.commit()
    yield str(match_id)
    with SessionLocal() as session:
        session.execute(delete(Match).where(Match.id == match_id))
        session.commit()


def add_estimate(
    match_id: str,
    estimate: str,
    outcome: str | None,
    market: str = "1x2_home",
    user_id: str = USER,
) -> UUID:
    analysis_id = UUID(insert_analysis(match_id, user_id, market=market))
    save_estimate(analysis_id, user_id, estimate, outcome)
    return analysis_id


def save_estimate(
    analysis_id: UUID, user_id: str | None, estimate: str = "0.5", outcome: str | None = None
) -> None:
    with SessionLocal() as session:
        session.add(
            UserEstimate(
                analysis_id=analysis_id,
                user_id=user_id,
                estimate=Decimal(estimate),
                actual_outcome=outcome,
            )
        )
        session.commit()


def add_feedback(
    match_id: str,
    verdict_right: bool | None,
    useful: bool | None = None,
    market: str = "1x2_home",
    user_id: str = USER,
) -> None:
    analysis_id = UUID(insert_analysis(match_id, user_id, market=market))
    with SessionLocal() as session:
        session.add(
            Feedback(
                analysis_id=analysis_id,
                user_id=user_id,
                useful=useful,
                verdict_right=verdict_right,
            )
        )
        session.commit()


def outcomes(analysis_id: UUID) -> list[str | None]:
    query = select(UserEstimate.actual_outcome).filter_by(analysis_id=analysis_id)
    with SessionLocal() as session:
        return list(session.scalars(query))


def test_get_user_calibration_empty(db: Session) -> None:
    result = get_user_calibration(db, USER)

    assert result["user_id"] == USER
    buckets = result["estimates"].pop("buckets")
    assert [bucket["count"] for bucket in buckets] == [0] * 10
    assert result["estimates"] == {
        "total": 0,
        "settled": 0,
        "pending": 0,
        "unmapped": 0,
        "brier_score": None,
    }
    assert result["feedback"] == {
        "total": 0,
        "useful_true": 0,
        "useful_false": 0,
        "verdict_right_true": 0,
        "verdict_right_false": 0,
    }


def test_get_user_calibration_with_estimates(db: Session, epl: str) -> None:
    add_estimate(epl, "0.7", "home")
    add_estimate(epl, "0.2", "away")
    add_estimate(epl, "0.5", None)
    add_estimate(epl, "0.9", "away", user_id=OTHER)

    result = get_user_calibration(db, USER)["estimates"]

    assert (result["total"], result["settled"], result["pending"]) == (3, 2, 1)
    assert result["brier_score"] == 0.065
    filled = {
        bucket["bucket"]: (bucket["mean_estimate"], bucket["actual_win_rate"])
        for bucket in result["buckets"]
        if bucket["count"]
    }
    assert filled == {"0.2-0.3": (0.2, 0.0), "0.7-0.8": (0.7, 1.0)}


def test_get_user_calibration_unmapped(db: Session, epl: str) -> None:
    add_estimate(epl, "0.7", "home", market="ou25_over")

    result = get_user_calibration(db, USER)["estimates"]

    assert (result["total"], result["settled"], result["unmapped"]) == (1, 0, 1)
    assert result["brier_score"] is None


def test_get_user_calibration_feedback_summary(db: Session, epl: str) -> None:
    add_feedback(epl, True, useful=True)
    add_feedback(epl, True, useful=False)
    add_feedback(epl, False, useful=True)
    add_feedback(epl, None, useful=None)
    add_feedback(epl, False, useful=False, user_id=OTHER)

    assert get_user_calibration(db, USER)["feedback"] == {
        "total": 4,
        "useful_true": 2,
        "useful_false": 1,
        "verdict_right_true": 2,
        "verdict_right_false": 1,
    }


def test_get_user_reliability(db: Session, epl: str, la_liga: str) -> None:
    add_feedback(la_liga, True, market="ou25_over")
    add_feedback(epl, True)
    add_feedback(epl, False, market="ou25_over")
    # Neither of these counts: no rating of the verdict, and another user.
    add_feedback(epl, None, useful=True, market="btts_yes")
    add_feedback(epl, False, user_id=OTHER)

    def groups(group_by: str) -> list[tuple[Any, ...]]:
        result = get_user_reliability(db, USER, group_by)
        assert result["group_by"] == group_by
        return [(g["key"], g["total"], g["accuracy"]) for g in result["groups"]]

    assert groups("league") == [("EPL", 2, 0.5), ("La Liga", 1, 1.0)]
    assert groups("market") == [("1x2_home", 1, 1.0), ("ou25_over", 2, 0.5)]


def test_get_user_reliability_without_ratings(db: Session, epl: str) -> None:
    add_feedback(epl, None, useful=True)
    assert get_user_reliability(db, USER) == {"group_by": "league", "groups": []}


def test_settle_estimates_updates_null_only(db: Session, epl: str) -> None:
    first = add_estimate(epl, "0.6", None)
    save_estimate(first, OTHER)
    second = add_estimate(epl, "0.6", "away")
    settlements = [
        {"analysis_id": first, "actual_outcome": "home"},
        {"analysis_id": second, "actual_outcome": "home"},
    ]

    assert settle_estimates(db, settlements) == {"processed": 2, "updated": 2}
    assert outcomes(first) == ["home", "home"]
    assert outcomes(second) == ["away"]
    assert settle_estimates(db, settlements) == {"processed": 2, "updated": 0}


def test_settle_estimates_unknown_analysis(db: Session) -> None:
    settlement = {"analysis_id": uuid4(), "actual_outcome": "home"}
    assert settle_estimates(db, [settlement]) == {"processed": 1, "updated": 0}
    assert settle_estimates(db, []) == {"processed": 0, "updated": 0}


def test_one_estimate_per_analysis_and_user(epl: str) -> None:
    """The unique index is partial, so it does not limit rows without a user."""
    analysis_id = add_estimate(epl, "0.6", None)
    save_estimate(analysis_id, None)
    save_estimate(analysis_id, None)
    with pytest.raises(IntegrityError, match="uq_user_estimates_analysis_user"):
        save_estimate(analysis_id, USER)
