"""The scheduled job behind the board: fetches odds, analyzes the next matches and sends alerts.

One failure never stops the job. It is added to `errors`, and the rest goes on.

Each analysis starts its own MCP server, like one requested by a user. A server shared by the
whole refresh would be stopped by the first user analysis that runs in between, because both use
the same client.
"""

import asyncio
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.schemas import AnalyzeRequest
from app.core.auth import Principal
from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.models import Analysis, Match, Notification, WatchlistItem
from app.db.session import SessionLocal
from app.services.analysis_runner import AnalysisResult, AnalysisRunError, run_analysis
from app.services.catalog import ticks_by_match
from app.services.odds_ingest import ingest_to_postgres
from app.services.watchlist_service import SYSTEM_SUBJECT, describe_movement, match_label

logger = get_logger(__name__)

# Without a saved profile, its analyses use the balanced risk appetite.
SYSTEM_PRINCIPAL = Principal(
    subject=SYSTEM_SUBJECT, is_guest=False, roles=["system"], token_type="system"
)


@dataclass
class MatchToAnalyze:
    id: UUID
    label: str
    league: str
    markets: list[str]


def _ingest(force_synthetic: bool) -> dict[str, Any]:
    with SessionLocal() as session:
        return ingest_to_postgres(session, force_synthetic=force_synthetic)


def _find_matches(
    now: datetime, window_hours: int, max_matches: int
) -> tuple[int, list[MatchToAnalyze]]:
    """Return the number of matches in the window, and the ones to analyze, watched ones first."""
    in_window = (
        Match.kickoff_utc >= now - timedelta(hours=1),
        Match.kickoff_utc <= now + timedelta(hours=window_hours),
        Match.status == "scheduled",
    )
    is_watched = select(WatchlistItem.id).where(WatchlistItem.match_id == Match.id).exists()
    with SessionLocal() as session:
        found = session.scalar(select(func.count()).select_from(Match).where(*in_window)) or 0
        matches = session.scalars(
            select(Match)
            .where(*in_window)
            .order_by(is_watched.desc(), Match.kickoff_utc, Match.id)
            .limit(max_matches)
        ).all()
        markets = {match.id: {get_settings().board_refresh_default_market} for match in matches}
        watched = session.execute(
            select(WatchlistItem.match_id, WatchlistItem.market)
            .where(WatchlistItem.match_id.in_(markets))
            .distinct()
        )
        for match_id, market in watched:
            markets[match_id].add(market)
        return found, [
            MatchToAnalyze(match.id, match_label(match), match.league, sorted(markets[match.id]))
            for match in matches
        ]


def _has_fresh_analysis(match_id: UUID, market: str, now: datetime) -> bool:
    max_age = timedelta(minutes=get_settings().board_refresh_skip_if_fresh_minutes)
    query = select(Analysis.id).where(
        Analysis.match_id == match_id,
        Analysis.market == market,
        Analysis.user_id == SYSTEM_SUBJECT,
        Analysis.created_at >= now - max_age,
    )
    with SessionLocal() as session:
        return session.scalar(query.limit(1)) is not None


# --- Alerts ---
def _previous_verdict(session: Session, match_id: UUID, market: str, new_id: str) -> str | None:
    return session.scalar(
        select(Analysis.verdict)
        .where(
            Analysis.match_id == match_id,
            Analysis.market == market,
            Analysis.user_id == SYSTEM_SUBJECT,
            Analysis.id != UUID(new_id),
        )
        .order_by(Analysis.created_at.desc(), Analysis.id.desc())
        .limit(1)
    )


def _last_alerted_price(
    session: Session, item: WatchlistItem, refs: list[dict[str, Any]]
) -> float | None:
    """Return the price at the item's last movement alert, or None if there was none."""
    query = (
        select(Notification)
        .where(
            Notification.user_id == item.user_id,
            Notification.payload["watchlist_id"].as_integer() == item.id,
        )
        .order_by(Notification.created_at.desc(), Notification.id.desc())
    )
    alerts = session.scalars(query).all()
    for alert in alerts:
        if alert.type == "watchlist_move":
            return float(alert.payload["current_price"])
    if alerts or item.last_notified_at is None:
        return None
    # The user deleted the notifications. That must not bring the same alert back.
    until = item.last_notified_at
    known = [ref for ref in refs if datetime.fromisoformat(ref["timestamp_iso"]) <= until]
    price = describe_movement(known)["current_best_odds"]
    return None if price is None else float(price)


def _has_moved(session: Session, item: WatchlistItem, refs: list[dict[str, Any]]) -> bool:
    """Return whether the price moved enough since the opening, and since the last alert."""
    movement = describe_movement(refs)
    if movement["movement_pct"] is None:
        return False
    threshold_pct = float(item.threshold_pct * 100)
    if abs(movement["movement_pct"]) < threshold_pct:
        return False
    alerted = _last_alerted_price(session, item, refs)
    if alerted is None:
        return True
    current = float(movement["current_best_odds"])
    return round(abs(current - alerted) / alerted * 100, 2) >= threshold_pct


def _send_alerts(match: MatchToAnalyze, market: str, result: AnalysisResult, now: datetime) -> int:
    """Notify the users who watch this market, at most once each, and return how many."""
    cooldown = timedelta(minutes=get_settings().watchlist_notify_cooldown_minutes)
    sent = 0
    with SessionLocal() as session:
        # Locked, so that two refreshes at once do not send the same alert twice.
        items = session.scalars(
            select(WatchlistItem)
            .where(WatchlistItem.match_id == match.id, WatchlistItem.market == market)
            .order_by(WatchlistItem.id)
            .with_for_update()
        ).all()
        if not items:
            return 0
        previous = _previous_verdict(session, match.id, market, result.analysis_id)
        refs = ticks_by_match(session, [match.id]).get(str(match.id), {}).get(market, [])
        movement = describe_movement(refs)
        for item in items:
            if item.last_notified_at is not None and now - item.last_notified_at < cooldown:
                continue
            if item.alert_on_verdict and previous is not None and previous != result.verdict:
                kind = "verdict_change"
                details = {
                    "prev_verdict": previous,
                    "new_verdict": result.verdict,
                    "confidence": result.confidence,
                    "ev_pct": result.ev_pct,
                }
            elif _has_moved(session, item, refs):
                kind = "watchlist_move"
                details = {
                    "movement_pct": movement["movement_pct"],
                    "threshold_pct": float(item.threshold_pct),
                    "opening_price": movement["opening_price"],
                    "current_price": movement["current_best_odds"],
                }
            else:
                continue
            payload = {
                "watchlist_id": item.id,
                "match_id": str(match.id),
                "match_label": match.label,
                "league": match.league,
                "market": market,
                **details,
                "analysis_id": result.analysis_id,
                "share_token": result.share_token,
            }
            session.add(Notification(user_id=item.user_id, type=kind, payload=payload))
            item.last_notified_at = now
            sent += 1
        session.commit()
    return sent


# --- The job ---
def _describe(error: Exception) -> str:
    # Other messages can contain SQL or connection details, and the summary ends up in the
    # public log of the GitHub workflow.
    if isinstance(error, AnalysisRunError):
        return f"{type(error).__name__}: {error}"
    return type(error).__name__


async def refresh_board(
    *,
    window_hours: int = 24,
    max_matches: int = 8,
    force_synthetic: bool = False,
    skip_ingest: bool = False,
    now_iso: str | None = None,
) -> dict[str, Any]:
    """Refresh the board and return a summary, see InternalRefreshBoardResponse."""
    started = time.perf_counter()
    errors: list[str] = []
    ingested = None
    if not skip_ingest:
        try:
            ingested = await asyncio.to_thread(_ingest, force_synthetic)
        except Exception as error:
            logger.exception("ingestion failed")
            errors.append(f"ingest failed: {_describe(error)}")

    # Taken after the ingestion, so that its prices count as known at this time.
    now = datetime.fromisoformat(now_iso) if now_iso else datetime.now(UTC)
    found = 0
    matches: list[MatchToAnalyze] = []
    try:
        found, matches = await asyncio.to_thread(_find_matches, now, window_hours, max_matches)
    except Exception as error:
        logger.exception("could not load the matches")
        errors.append(f"loading matches failed: {_describe(error)}")

    analyzed: set[UUID] = set()
    created = skipped = sent = 0
    for match in matches:
        for market in match.markets:
            place = f"match={match.id} market={market}"
            try:
                if await asyncio.to_thread(_has_fresh_analysis, match.id, market, now):
                    skipped += 1
                    continue
                analyzed.add(match.id)
                payload = AnalyzeRequest.model_validate(
                    {"match_id": match.id, "selection": market, "depth_mode": "deep"}
                )
                result = await run_analysis(SYSTEM_PRINCIPAL, payload)
            except Exception as error:
                logger.exception("analysis failed for %s", place)
                errors.append(f"analysis failed for {place}: {_describe(error)}")
                continue
            created += 1
            if result.errors:
                # The run was saved, but a step failed, for example because of a rate limit.
                errors.append(
                    f"analysis {result.analysis_id} for {place} has {len(result.errors)} "
                    "error(s), see its report"
                )
            try:
                sent += await asyncio.to_thread(_send_alerts, match, market, result, now)
            except Exception as error:
                logger.exception("alerts failed for %s", place)
                errors.append(f"alerts failed for {place}: {_describe(error)}")

    return {
        "window_hours": window_hours,
        "max_matches": max_matches,
        "matches_found": found,
        "matches_analyzed": len(analyzed),
        "analyses_created": created,
        "alerts_fired": sent,
        "notifications_inserted": sent,
        "skipped_fresh": skipped,
        "ingested": ingested,
        "errors": errors,
        "duration_ms": int((time.perf_counter() - started) * 1000),
    }
