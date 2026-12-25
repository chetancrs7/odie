"""Reads and writes the watchlist and the in-app notifications of signed-in users.

Every query is limited to the user's own rows. Someone else's row is treated like one that does
not exist, so that the answers do not reveal it.
"""

from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.orm import Session

from app.api.v1.schemas import WatchlistItemIn, WatchlistItemUpdate
from app.core.errors import conflict, not_found
from app.db.models import Analysis, Match, Notification, WatchlistItem
from app.services.bet_slip import current_best_odds
from app.services.catalog import ticks_by_match
from app.services.profile_service import ensure_profile_row

# The owner of the analyses that the board refresh creates
SYSTEM_SUBJECT = "system"


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat()


def match_label(match: Match) -> str:
    return f"{match.home_team} vs {match.away_team}"


def describe_movement(refs: list[dict[str, Any]]) -> dict[str, Any]:
    """Compare the opening price of one market's ticks, given oldest first, with the best
    current one.

    The opening price is the first one marked as such, or else the first one. The two prices can
    come from different bookmakers.
    """
    current = current_best_odds(refs)
    if current is None:
        return {"current_best_odds": None, "opening_price": None, "movement_pct": None}
    opening = float(next((ref for ref in refs if ref["is_opening"]), refs[0])["price"])
    return {
        "current_best_odds": f"{current:.3f}",
        "opening_price": f"{opening:.3f}",
        "movement_pct": round((current - opening) / opening * 100, 2),
    }


# --- Watchlist ---
def _latest_analyses(
    db: Session, items: Sequence[WatchlistItem]
) -> dict[tuple[UUID, str], Analysis]:
    """Return the latest analysis of the board refresh per match and market."""
    analyses = db.scalars(
        select(Analysis)
        .where(
            Analysis.match_id.in_({item.match_id for item in items}),
            Analysis.market.in_({item.market for item in items}),
            Analysis.user_id == SYSTEM_SUBJECT,
        )
        .ext(distinct_on(Analysis.match_id, Analysis.market))
        .order_by(
            Analysis.match_id, Analysis.market, Analysis.created_at.desc(), Analysis.id.desc()
        )
    )
    return {(analysis.match_id, analysis.market): analysis for analysis in analyses}


def _describe_analysis(analysis: Analysis | None) -> dict[str, Any]:
    if analysis is None:
        return {}
    confidence, ev_pct = analysis.confidence, analysis.ev_pct
    return {
        "latest_verdict": analysis.verdict,
        "latest_confidence": None if confidence is None else float(confidence),
        "latest_ev_pct": None if ev_pct is None else float(ev_pct),
        "latest_analysis_id": str(analysis.id),
        "latest_share_token": analysis.share_token,
        "latest_analysis_at_iso": _iso(analysis.created_at),
    }


def _describe_items(db: Session, items: Sequence[WatchlistItem]) -> list[dict[str, Any]]:
    """Add the match, the odds and the latest verdict, with one query for each of them."""
    if not items:
        return []
    match_ids = {item.match_id for item in items}
    matches = {
        match.id: match for match in db.scalars(select(Match).where(Match.id.in_(match_ids)))
    }
    ticks = ticks_by_match(db, list(match_ids))
    analyses = _latest_analyses(db, items)
    described = []
    for item in items:
        match = matches[item.match_id]
        notified_at = item.last_notified_at
        described.append(
            {
                "id": item.id,
                "match_id": str(item.match_id),
                "match_label": match_label(match),
                "league": match.league,
                "kickoff_iso": _iso(match.kickoff_utc),
                "market": item.market,
                "threshold_pct": float(item.threshold_pct),
                "alert_on_verdict": item.alert_on_verdict,
                "last_notified_at_iso": _iso(notified_at) if notified_at else None,
                "created_at_iso": _iso(item.created_at),
                **describe_movement(ticks.get(str(item.match_id), {}).get(item.market, [])),
                **_describe_analysis(analyses.get((item.match_id, item.market))),
            }
        )
    return described


def list_watchlist(db: Session, user_id: str) -> list[dict[str, Any]]:
    """Return the user's whole watchlist, newest first."""
    items = db.scalars(
        select(WatchlistItem)
        .where(WatchlistItem.user_id == user_id)
        .order_by(WatchlistItem.created_at.desc(), WatchlistItem.id.desc())
    ).all()
    return _describe_items(db, items)


def create_watchlist_item(db: Session, user_id: str, payload: WatchlistItemIn) -> dict[str, Any]:
    """Watch a market of a match. Raises a 404 error without the match, and 409 if watched."""
    if db.get(Match, payload.match_id) is None:
        raise not_found("Match not found")
    # The watchlist refers to the profile, which a user may not have saved yet.
    ensure_profile_row(db, user_id)
    # Not checked beforehand, because two requests at once would both pass the check.
    item = db.scalars(
        insert(WatchlistItem)
        .values(
            user_id=user_id,
            match_id=payload.match_id,
            market=payload.market,
            threshold_pct=Decimal(str(payload.threshold_pct)),
            alert_on_verdict=payload.alert_on_verdict,
        )
        .on_conflict_do_nothing(constraint="uq_watchlist_user_match_market")
        .returning(WatchlistItem)
    ).one_or_none()
    db.commit()
    if item is None:
        existing_id = db.scalar(
            select(WatchlistItem.id).filter_by(
                user_id=user_id, match_id=payload.match_id, market=payload.market
            )
        )
        raise conflict(
            "conflict", "Already watching this match and market", {"watchlist_id": existing_id}
        )
    return _describe_items(db, [item])[0]


def update_watchlist_item(
    db: Session, user_id: str, watchlist_id: int, payload: WatchlistItemUpdate
) -> dict[str, Any]:
    """Change the given settings of an item. Raises a 404 error if the user has no such item."""
    item = db.scalars(
        select(WatchlistItem).filter_by(id=watchlist_id, user_id=user_id)
    ).one_or_none()
    if item is None:
        raise not_found("Watchlist item not found")
    if payload.threshold_pct is not None:
        item.threshold_pct = Decimal(str(payload.threshold_pct))
    if payload.alert_on_verdict is not None:
        item.alert_on_verdict = payload.alert_on_verdict
    db.commit()
    return _describe_items(db, [item])[0]


def delete_watchlist_item(db: Session, user_id: str, watchlist_id: int) -> None:
    """Delete an item, if the user has it. Notifications about it stay."""
    db.execute(
        delete(WatchlistItem).where(
            WatchlistItem.id == watchlist_id, WatchlistItem.user_id == user_id
        )
    )
    db.commit()


# --- Notifications ---
def _describe_notification(row: Notification) -> dict[str, Any]:
    return {
        "id": row.id,
        "type": row.type,
        "payload": row.payload,
        "read": row.read,
        "created_at_iso": _iso(row.created_at),
    }


def unread_notifications_count(db: Session, user_id: str) -> int:
    query = select(func.count()).select_from(Notification).filter_by(user_id=user_id, read=False)
    return db.scalar(query) or 0


def list_notifications(
    db: Session, user_id: str, *, read: bool | None = None, limit: int = 20, offset: int = 0
) -> tuple[list[dict[str, Any]], int, int]:
    """Return one page, newest first, the number that fit the filter, and the number unread."""
    filters = [Notification.user_id == user_id]
    if read is not None:
        filters.append(Notification.read.is_(read))
    total = db.scalar(select(func.count()).select_from(Notification).where(*filters)) or 0
    rows = db.scalars(
        select(Notification)
        .where(*filters)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(limit)
        .offset(offset)
    )
    items = [_describe_notification(row) for row in rows]
    return items, total, unread_notifications_count(db, user_id)


def mark_notification_read(db: Session, user_id: str, notification_id: int) -> dict[str, Any]:
    """Mark a notification as read. Raises a 404 error if the user has no such notification."""
    row = db.scalars(
        update(Notification)
        .where(Notification.id == notification_id, Notification.user_id == user_id)
        .values(read=True)
        .returning(Notification)
    ).one_or_none()
    if row is None:
        raise not_found("Notification not found")
    db.commit()
    return _describe_notification(row)


def mark_all_notifications_read(db: Session, user_id: str) -> int:
    """Mark all notifications as read and return how many were unread."""
    updated = db.scalars(
        update(Notification)
        .where(Notification.user_id == user_id, Notification.read.is_(False))
        .values(read=True)
        .returning(Notification.id)
    ).all()
    db.commit()
    return len(updated)


def delete_notification(db: Session, user_id: str, notification_id: int) -> None:
    """Delete a notification, if the user has it."""
    db.execute(
        delete(Notification).where(
            Notification.id == notification_id, Notification.user_id == user_id
        )
    )
    db.commit()
