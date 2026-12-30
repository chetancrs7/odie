"""Read queries for matches, odds, the board and saved analyses. All return JSON-ready dicts."""

from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, exists, func, select
from sqlalchemy.orm import Session, aliased

from app.agents.state import MARKET_GROUPS
from app.core.config import get_settings
from app.db.models import Analysis, BetContext, Match, OddsTick, UserClaim
from app.services.share_view import public_report

ALL_MARKETS = [market for markets in MARKET_GROUPS.values() for market in markets]


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat()


def _as_utc(moment: datetime) -> datetime:
    """Read a time without a time zone as UTC."""
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _to_float(value: Decimal | None, digits: int) -> float | None:
    return None if value is None else round(float(value), digits)


def _change_pct(before: float, after: float) -> float:
    return round((after - before) / before * 100, 2) if before else 0.0


# --- Odds ---
def _tick_to_ref(tick: Any) -> dict[str, Any]:
    return {
        "market": tick.market,
        "bookmaker": tick.bookmaker,
        "price": f"{tick.price:.3f}",
        "timestamp_iso": _iso(tick.timestamp),
        "is_opening": tick.is_opening,
        "is_closing": tick.is_closing,
    }


def summarize_ticks(refs: list[dict[str, Any]]) -> dict[str, Any]:
    """Compare the first and last price of one market's ticks, given oldest first.

    The agents use movement_stats() instead, which compares prices per bookmaker.
    """
    if not refs:
        return _summary_without_prices(0)
    prices = [float(ref["price"]) for ref in refs]
    opening, current = prices[0], prices[-1]
    if current == opening:
        direction = "flat"
    else:
        direction = "down" if current < opening else "up"
    return {
        "opening_price": opening,
        "current_price": current,
        "min_price": min(prices),
        "max_price": max(prices),
        "movement_pct": _change_pct(opening, current),
        "direction": direction,
        "n_ticks": len(refs),
    }


def _summary_without_prices(n_ticks: int) -> dict[str, Any]:
    names = ("opening_price", "current_price", "min_price", "max_price", "movement_pct")
    return {**dict.fromkeys(names), "direction": "flat", "n_ticks": n_ticks}


def ticks_by_match(
    db: Session, match_ids: Sequence[UUID]
) -> dict[str, dict[str, list[dict[str, Any]]]]:
    """Return ticks per match and market, oldest first."""
    grouped: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    if not match_ids:
        return grouped
    # Plain columns, because loading thousands of ORM objects is several times slower.
    rows = db.execute(
        select(
            OddsTick.match_id,
            OddsTick.market,
            OddsTick.bookmaker,
            OddsTick.price,
            OddsTick.timestamp,
            OddsTick.is_opening,
            OddsTick.is_closing,
        )
        .where(OddsTick.match_id.in_(match_ids))
        .order_by(OddsTick.timestamp, OddsTick.id)
    )
    for row in rows:
        grouped[str(row.match_id)][row.market].append(_tick_to_ref(row))
    return grouped


def _latest_prices(refs: list[dict[str, Any]]) -> dict[str, str]:
    """Return the latest price per bookmaker."""
    return {ref["bookmaker"]: ref["price"] for ref in refs}


def _market_summary(refs: list[dict[str, Any]]) -> dict[str, Any]:
    latest = _latest_prices(refs)
    # The name decides between equal prices, so that the answer does not vary.
    best = min(latest, key=lambda bookmaker: (-float(latest[bookmaker]), bookmaker))
    opening = refs[0]["price"]
    return {
        "best_price": latest[best],
        "best_bookmaker": best,
        "opening_price": opening,
        "movement_pct": _change_pct(float(opening), float(latest[best])),
        "n_ticks": len(refs),
    }


def odds_summary_for_matches(
    db: Session, match_ids: Sequence[UUID]
) -> dict[str, dict[str, dict[str, Any]]]:
    """Return the best current price and the movement, per match and market."""
    return {
        match_id: {market: _market_summary(refs) for market, refs in markets.items()}
        for match_id, markets in ticks_by_match(db, match_ids).items()
    }


def get_odds_history(
    db: Session,
    match_id: UUID,
    *,
    market: str | None = None,
    market_group: str | None = None,
    bookmaker: str | None = None,
) -> dict[str, Any] | None:
    """Return a match's ticks, oldest first, or None if there is no such match."""
    if db.get(Match, match_id) is None:
        return None
    if market:
        markets = [market]
    elif market_group:
        markets = MARKET_GROUPS[market_group]
    else:
        markets = ALL_MARKETS
    statement = select(OddsTick).where(OddsTick.match_id == match_id, OddsTick.market.in_(markets))
    if bookmaker:
        statement = statement.where(OddsTick.bookmaker == bookmaker)
    ticks = db.scalars(statement.order_by(OddsTick.timestamp, OddsTick.id))
    refs = [_tick_to_ref(tick) for tick in ticks]

    by_market: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ref in refs:
        by_market[ref["market"]].append(ref)
    return {
        "match_id": str(match_id),
        "market": market,
        "market_group": market_group,
        "markets": markets,
        "bookmaker": bookmaker,
        "ticks": refs,
        "summary": summarize_ticks(refs) if market else _summary_without_prices(len(refs)),
        "summaries": {
            name: summarize_ticks(by_market[name]) for name in markets if name in by_market
        },
        "bookmakers": sorted({ref["bookmaker"] for ref in refs}),
    }


# --- Matches ---
def _match_fields(match: Match) -> dict[str, Any]:
    return {
        "id": str(match.id),
        "external_id": match.external_id,
        "league": match.league,
        "home_team": match.home_team,
        "away_team": match.away_team,
        "kickoff_iso": _iso(match.kickoff_utc),
        "status": match.status,
        "created_at_iso": _iso(match.created_at),
        "updated_at_iso": _iso(match.updated_at),
    }


def match_exists(db: Session, match_id: UUID) -> bool:
    return db.scalar(select(Match.id).where(Match.id == match_id)) is not None


def list_matches(
    db: Session,
    *,
    league: str | None = None,
    status: str | None = None,
    from_dt: datetime | None = None,
    to_dt: datetime | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    """Return one page of matches by kickoff time, and the number of all that fit the filters."""
    filters: list[ColumnElement[bool]] = []
    if league is not None:
        filters.append(Match.league == league)
    if status is not None:
        filters.append(Match.status == status)
    if from_dt is not None:
        filters.append(Match.kickoff_utc >= _as_utc(from_dt))
    if to_dt is not None:
        filters.append(Match.kickoff_utc <= _as_utc(to_dt))
    total = db.scalar(select(func.count()).select_from(Match).where(*filters)) or 0
    matches = db.scalars(
        select(Match)
        .where(*filters)
        .order_by(Match.kickoff_utc, Match.id)
        .limit(limit)
        .offset(offset)
    ).all()
    summaries = odds_summary_for_matches(db, [match.id for match in matches])
    items = [
        {**_match_fields(match), "odds_summary": summaries.get(str(match.id), {})}
        for match in matches
    ]
    return items, total


def get_match_detail(db: Session, match_id: UUID) -> dict[str, Any] | None:
    """Return a match with each bookmaker's latest prices, or None."""
    match = db.get(Match, match_id)
    if match is None:
        return None
    markets = ticks_by_match(db, [match_id]).get(str(match_id), {})
    return {
        **_match_fields(match),
        "odds_summary": {market: _market_summary(refs) for market, refs in markets.items()},
        "markets_prices": {market: _latest_prices(refs) for market, refs in markets.items()},
    }


# --- Board ---
def get_board(db: Session, *, window_hours: int = 48, limit: int = 50) -> list[dict[str, Any]]:
    """Return the next matches, each with its latest analysis of the board's market.

    Everyone sees the board, so it only shows analyses by the board refresh ("system") and the
    sample data (no user). The filters for bets, claims and appetites are a second safeguard.
    """
    now = datetime.now(UTC)
    matches = db.scalars(
        select(Match)
        .where(
            Match.kickoff_utc >= now - timedelta(hours=1),
            Match.kickoff_utc <= now + timedelta(hours=window_hours),
        )
        .order_by(Match.kickoff_utc, Match.id)
        .limit(limit)
    ).all()
    position = func.row_number().over(
        partition_by=Analysis.match_id, order_by=(Analysis.created_at.desc(), Analysis.id)
    )
    appetite = Analysis.report_json["meta"]["risk_assessment"]["appetite"].astext
    ranked = (
        select(Analysis, position.label("position"))
        .where(
            Analysis.match_id.in_([match.id for match in matches]),
            Analysis.user_id.is_(None) | (Analysis.user_id == "system"),
            Analysis.market == get_settings().board_refresh_default_market,
            ~exists().where(BetContext.analysis_id == Analysis.id),
            ~exists().where(UserClaim.analysis_id == Analysis.id),
            # Sample data and quick analyses do not have the field.
            func.coalesce(appetite, "balanced") == "balanced",
        )
        .subquery()
    )
    ranked_analysis = aliased(Analysis, ranked)
    latest = {
        analysis.match_id: analysis
        for analysis in db.scalars(select(ranked_analysis).where(ranked.c.position == 1))
    }
    return [_board_item(match, latest.get(match.id)) for match in matches]


def _board_item(match: Match, analysis: Analysis | None) -> dict[str, Any]:
    fields = _match_fields(match)
    names = ("id", "league", "home_team", "away_team", "kickoff_iso", "status")
    return {
        "match": {name: fields[name] for name in names},
        "has_analysis": analysis is not None,
        "latest_analysis": analysis
        and {
            "analysis_id": str(analysis.id),
            "selection": analysis.market,
            "verdict": analysis.verdict,
            "confidence": _to_float(analysis.confidence, 4),
            "ev_pct": _to_float(analysis.ev_pct, 2),
            "share_token": analysis.share_token,
            "created_at_iso": _iso(analysis.created_at),
            "is_placeholder": _is_placeholder(analysis),
        },
    }


# --- Saved analyses ---
def _is_placeholder(analysis: Analysis) -> bool:
    # The seed script puts the flag at the top level, and the runner puts it into `meta`.
    report = analysis.report_json
    return bool(report.get("is_placeholder") or report.get("meta", {}).get("is_placeholder"))


def _analysis_summary(analysis: Analysis, match: Match) -> dict[str, Any]:
    return {
        "id": str(analysis.id),
        "match_id": str(analysis.match_id),
        "match_label": f"{match.home_team} vs {match.away_team}",
        "league": match.league,
        "selection": analysis.market,
        "depth_mode": analysis.depth_mode,
        "verdict": analysis.verdict,
        "confidence": _to_float(analysis.confidence, 4),
        "ev_pct": _to_float(analysis.ev_pct, 2),
        "share_token": analysis.share_token,
        "created_at_iso": _iso(analysis.created_at),
    }


def list_analyses(
    db: Session, user_id: str, *, limit: int = 20, offset: int = 0
) -> tuple[list[dict[str, Any]], int]:
    """Return one page of a user's analyses, newest first, and the number of all."""
    total = db.scalar(select(func.count()).select_from(Analysis).where(Analysis.user_id == user_id))
    rows = db.execute(
        select(Analysis, Match)
        .join(Match, Match.id == Analysis.match_id)
        .where(Analysis.user_id == user_id)
        .order_by(Analysis.created_at.desc(), Analysis.id)
        .limit(limit)
        .offset(offset)
    )
    return [_analysis_summary(analysis, match) for analysis, match in rows], total or 0


def describe_analysis(db: Session, analysis: Analysis) -> dict[str, Any]:
    """Return an analysis with its full report."""
    match = db.get_one(Match, analysis.match_id)
    return {
        **_analysis_summary(analysis, match),
        "report": analysis.report_json,
        "latency_ms": analysis.latency_ms,
        "errors": analysis.report_json.get("meta", {}).get("errors", []),
        "is_placeholder": _is_placeholder(analysis),
    }


def describe_shared_analysis(db: Session, analysis: Analysis) -> dict[str, Any]:
    """Return an analysis for a reader with its share link, without stake or bankroll."""
    described = describe_analysis(db, analysis)
    return {**described, "report": public_report(described["report"])}
