"""The betting preferences of the signed-in user."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.v1.schemas import UserProfileIn, UserProfileOut
from app.core.auth import CurrentUser
from app.db.session import get_db
from app.services import profile_service

router = APIRouter(prefix="/me/profile", tags=["profile"])

Db = Annotated[Session, Depends(get_db)]


@router.get("", response_model=UserProfileOut)
def get_my_profile(user: CurrentUser, db: Db) -> dict[str, Any]:
    """Return the profile, or the defaults without timestamps if none was saved."""
    return profile_service.get_or_defaults(db, user.subject)


@router.put("", response_model=UserProfileOut)
def put_my_profile(payload: UserProfileIn, user: CurrentUser, db: Db) -> dict[str, Any]:
    """Replace the profile. Fields that are left out are set to their defaults."""
    row = profile_service.upsert_profile(db, user.subject, payload)
    return profile_service.profile_to_dict(row, user.subject)


@router.delete("", status_code=204)
def delete_my_profile(user: CurrentUser, db: Db) -> None:
    """Delete the profile, the watchlist and the notifications, if any. Analyses are kept."""
    profile_service.delete_profile(db, user.subject)
