"""Reads and writes the betting preferences of signed-in users."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.api.v1.schemas import UserProfileIn
from app.db.models import UserProfile


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat()


def profile_to_dict(row: UserProfile | None, user_id: str) -> dict[str, Any]:
    """Return a profile as JSON-ready data. Without a row, these are the defaults."""
    if row is None:
        return {
            "user_id": user_id,
            **UserProfileIn().model_dump(),
            "created_at_iso": None,
            "updated_at_iso": None,
        }
    return {
        "user_id": row.user_id,
        "risk_appetite": row.risk_appetite,
        "bankroll_band": row.bankroll_band,
        "max_exposure_pct": float(row.max_exposure_pct),
        "books": list(row.books),
        "leagues": list(row.leagues),
        "depth_default": row.depth_default,
        "created_at_iso": _iso(row.created_at),
        "updated_at_iso": _iso(row.updated_at),
    }


def get_profile(db: Session, user_id: str) -> UserProfile | None:
    return db.get(UserProfile, user_id)


def get_or_defaults(db: Session, user_id: str) -> dict[str, Any]:
    """Return the user's profile, or the defaults if there is none. Never saves one."""
    return profile_to_dict(get_profile(db, user_id), user_id)


def upsert_profile(db: Session, user_id: str, payload: UserProfileIn) -> UserProfile:
    """Save all fields of a profile, whether or not there is one already."""
    fields = payload.model_dump()
    db.execute(
        insert(UserProfile)
        .values(user_id=user_id, **fields)
        .on_conflict_do_update(
            index_elements=[UserProfile.user_id], set_={**fields, "updated_at": func.now()}
        )
    )
    db.commit()
    # Overwrites an older copy that the session may still hold.
    query = select(UserProfile).where(UserProfile.user_id == user_id)
    return db.execute(query, execution_options={"populate_existing": True}).scalar_one()


def ensure_profile_row(db: Session, user_id: str) -> UserProfile:
    """Return the user's profile, and save one with the defaults if there is none."""
    db.execute(
        insert(UserProfile)
        .values(user_id=user_id, **UserProfileIn().model_dump())
        .on_conflict_do_nothing(index_elements=[UserProfile.user_id])
    )
    db.commit()
    return db.get_one(UserProfile, user_id)


def delete_profile(db: Session, user_id: str) -> bool:
    """Delete a profile and return whether there was one.

    The database also deletes the user's watchlist and notifications. Analyses stay, because
    they do not refer to the profile.
    """
    deleted = db.scalars(
        delete(UserProfile).where(UserProfile.user_id == user_id).returning(UserProfile.user_id)
    ).all()
    db.commit()
    return bool(deleted)
