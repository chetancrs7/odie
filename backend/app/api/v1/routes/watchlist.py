"""The matches and markets that the signed-in user wants alerts for."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.v1.schemas import (
    WatchlistItemIn,
    WatchlistItemOut,
    WatchlistItemUpdate,
    WatchlistListResponse,
)
from app.core.auth import CurrentUser
from app.db.session import get_db
from app.services import watchlist_service

router = APIRouter(prefix="/watchlist", tags=["watchlist"])

Db = Annotated[Session, Depends(get_db)]


@router.get("", response_model=WatchlistListResponse)
def get_watchlist(user: CurrentUser, db: Db) -> dict[str, Any]:
    """Return the watchlist, newest first, with current odds and the latest verdicts."""
    items = watchlist_service.list_watchlist(db, user.subject)
    unread = watchlist_service.unread_notifications_count(db, user.subject)
    return {"items": items, "total": len(items), "unread_notifications": unread}


@router.post("", status_code=201, response_model=WatchlistItemOut)
def post_watchlist_item(payload: WatchlistItemIn, user: CurrentUser, db: Db) -> dict[str, Any]:
    """Watch a market of a match."""
    return watchlist_service.create_watchlist_item(db, user.subject, payload)


@router.patch("/{watchlist_id}", response_model=WatchlistItemOut)
def patch_watchlist_item(
    watchlist_id: int, payload: WatchlistItemUpdate, user: CurrentUser, db: Db
) -> dict[str, Any]:
    """Change the threshold or the verdict alerts. Fields that are left out stay the same."""
    return watchlist_service.update_watchlist_item(db, user.subject, watchlist_id, payload)


@router.delete("/{watchlist_id}", status_code=204)
def delete_watchlist_item(watchlist_id: int, user: CurrentUser, db: Db) -> None:
    """Stop watching. Notifications are kept. Also a 204 if the user has no such item."""
    watchlist_service.delete_watchlist_item(db, user.subject, watchlist_id)
