"""The in-app notifications of the signed-in user. The board refresh creates them."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.v1.schemas import NotificationListResponse, NotificationOut, ReadAllResponse
from app.core.auth import CurrentUser
from app.db.session import get_db
from app.services import watchlist_service

router = APIRouter(prefix="/notifications", tags=["notifications"])

Db = Annotated[Session, Depends(get_db)]


@router.get("", response_model=NotificationListResponse)
def get_notifications(
    user: CurrentUser,
    db: Db,
    read: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    """Return notifications, newest first. `unread_count` does not depend on the filter."""
    items, total, unread = watchlist_service.list_notifications(
        db, user.subject, read=read, limit=limit, offset=offset
    )
    return {"items": items, "total": total, "unread_count": unread}


@router.post("/read-all", response_model=ReadAllResponse)
def post_read_all(user: CurrentUser, db: Db) -> dict[str, int]:
    """Mark all notifications as read."""
    return {"updated": watchlist_service.mark_all_notifications_read(db, user.subject)}


@router.post("/{notification_id}/read", response_model=NotificationOut)
def post_read(notification_id: int, user: CurrentUser, db: Db) -> dict[str, Any]:
    """Mark one notification as read."""
    return watchlist_service.mark_notification_read(db, user.subject, notification_id)


@router.delete("/{notification_id}", status_code=204)
def delete_notification(notification_id: int, user: CurrentUser, db: Db) -> None:
    """Delete a notification. Also a 204 if the user has no such notification."""
    watchlist_service.delete_notification(db, user.subject, notification_id)
