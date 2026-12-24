"""MCP server that exposes Odie's data as tools.

The tools are plain functions that return JSON types, so they can also be called directly.
With the stdio transport, stdout belongs to the protocol: print to stderr only.
"""

import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.agents.state import MARKET_GROUPS
from app.core.config import get_settings
from app.db.models import Match, NewsItem, OddsTick, Precedent, TeamForm
from app.db.session import SessionLocal
from app.services.embeddings import embed_text

NEWS_BODY_CHARS = 500

# The same text embedded twice in the same mode gives almost exactly 1.
CANARY_MIN_SIMILARITY = 0.99
_canary_checked = False
_canary_warned = False

mcp = FastMCP(
    "odie-mcp",
    instructions=("Odie data-access tools for match, odds, news, form, and precedent retrieval."),
)


class InvalidRequestError(ToolError, ValueError):
    """A bad argument. As a ToolError it reaches the client without a logged traceback."""


def _parse_match_id(match_id: str) -> UUID:
    try:
        return UUID(match_id)
    except ValueError as error:
        raise InvalidRequestError(f"invalid match_id: {match_id}") from error


def _parse_time(value: str) -> datetime:
    """Parse an ISO 8601 time. Without a time zone it is taken as UTC."""
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as error:
        raise InvalidRequestError(f"invalid since_iso: {value}") from error
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _latest_ticks(match_id: str, markets: Sequence[str], limit: int) -> list[dict[str, Any]]:
    """Return the newest `limit` ticks, sorted oldest first."""
    with SessionLocal() as session:
        ticks = session.scalars(
            select(OddsTick)
            .where(OddsTick.match_id == _parse_match_id(match_id), OddsTick.market.in_(markets))
            .order_by(OddsTick.timestamp.desc(), OddsTick.id.desc())
            .limit(limit)
        ).all()
        return [
            {
                "market": tick.market,
                "bookmaker": tick.bookmaker,
                "price": f"{tick.price:.3f}",
                "timestamp_iso": tick.timestamp.isoformat(),
                "is_opening": tick.is_opening,
                "is_closing": tick.is_closing,
            }
            for tick in reversed(ticks)
        ]


@mcp.tool()
def get_match_info(match_id: str) -> dict[str, Any]:
    """Return a match: teams, league, kickoff time and status. Fails if it does not exist."""
    match_uuid = _parse_match_id(match_id)
    with SessionLocal() as session:
        match = session.get(Match, match_uuid)
        if match is None:
            raise InvalidRequestError(f"match {match_id} not found")
        return {
            "id": str(match.id),
            "external_id": match.external_id,
            "league": match.league,
            "home_team": match.home_team,
            "away_team": match.away_team,
            "kickoff_iso": match.kickoff_utc.isoformat(),
            "status": match.status,
        }


@mcp.tool()
def get_odds_history(match_id: str, market: str, limit: int = 50) -> list[dict[str, Any]]:
    """Return the newest odds ticks of one selection, such as 1x2_home, oldest first."""
    return _latest_ticks(match_id, [market], limit)


@mcp.tool()
def get_market_context_ticks(
    match_id: str, market_group: str, limit: int = 50
) -> list[dict[str, Any]]:
    """Return the newest ticks of every selection in a market (1x2, ou25 or btts), oldest first."""
    if market_group not in MARKET_GROUPS:
        raise InvalidRequestError(f"unknown market_group: {market_group}")
    return _latest_ticks(match_id, MARKET_GROUPS[market_group], limit)


@mcp.tool()
def get_team_news(match_id: str, limit: int = 10) -> list[dict[str, Any]]:
    """Return news stories about a match, newest first."""
    match_uuid = _parse_match_id(match_id)
    with SessionLocal() as session:
        items = session.scalars(
            select(NewsItem)
            .where(NewsItem.match_id == match_uuid)
            .order_by(NewsItem.published_at.desc(), NewsItem.id)
            .limit(limit)
        ).all()
        return [
            {
                "id": item.id,
                "source": item.source,
                "title": item.title,
                "body": item.body,
                "url": item.url,
                "published_at_iso": item.published_at.isoformat(),
            }
            for item in items
        ]


@mcp.tool()
def get_team_form(team_name: str, league_code: int) -> dict[str, Any]:
    """Return a team's averages over its last 5 matches, or found=false if there are none.

    League codes: EPL 0, La Liga 1, Serie A 2, Bundesliga 3, Ligue 1 4.
    """
    with SessionLocal() as session:
        form = session.scalar(
            select(TeamForm).where(
                TeamForm.team_name == team_name, TeamForm.league_code == league_code
            )
        )
        if form is None:
            return {"found": False, "team_name": team_name, "league_code": league_code}
        return {
            "found": True,
            "team_name": form.team_name,
            "league_code": form.league_code,
            "form_5": float(form.last_5_points_avg),
            "goals_for_5": float(form.goals_for_5_avg),
            "goals_against_5": float(form.goals_against_5_avg),
            "rest_days": form.rest_days,
        }


def _check_embedding_mode(session: Session) -> None:
    """Warn if stored embeddings were made in another mode than EMBEDDING_FAST.

    Embeds one stored summary again and compares the two vectors. Runs once per process.
    """
    global _canary_checked, _canary_warned
    if _canary_checked:
        return
    _canary_checked = True
    canary = session.scalars(
        select(Precedent).where(Precedent.embedding.isnot(None)).order_by(Precedent.id).limit(1)
    ).first()
    if canary is None:
        return
    fresh = embed_text(canary.summary, fast=get_settings().embedding_fast)
    distance = session.scalar(
        select(Precedent.embedding.cosine_distance(fresh)).where(Precedent.id == canary.id)
    )
    similarity = 1.0 - float(distance or 0.0)
    if similarity < CANARY_MIN_SIMILARITY and not _canary_warned:
        _canary_warned = True
        sys.stderr.write(
            f"WARN: embedding mode mismatch — canary similarity {similarity:.3f}. "
            "Check EMBEDDING_FAST vs seed mode.\n"
        )


def _search_all_rows(session: Session) -> None:
    """Let filtered searches go on until they have enough rows.

    By default the vector index stops after about 40 rows, before the filters are applied.
    """
    session.execute(text("SET LOCAL hnsw.iterative_scan = strict_order"))


@mcp.tool()
def search_precedents(
    query: str,
    k: int = 5,
    movement_type: str | None = None,
    league: str | None = None,
    keyword: str | None = None,
) -> list[dict[str, Any]]:
    """Return the k past line movements whose descriptions are most similar to the query.

    With a keyword, up to half of the results are the best ones that contain it.
    """
    if not query.strip():
        return []
    vector = embed_text(query, fast=get_settings().embedding_fast)
    distance = Precedent.embedding.cosine_distance(vector)
    statement = select(Precedent, distance).where(Precedent.embedding.isnot(None))
    if movement_type is not None:
        statement = statement.where(Precedent.movement_type == movement_type)
    if league is not None:
        statement = statement.where(Precedent.league == league)
    statement = statement.order_by(distance)

    with SessionLocal() as session:
        _check_embedding_mode(session)
        _search_all_rows(session)
        rows = list(session.execute(statement.limit(k)))
        if keyword:
            contains = Precedent.summary.icontains(keyword, autoescape=True)
            matches = list(session.execute(statement.where(contains).limit(max(1, k // 2))))
            # Matches first, so that they are kept. They have their real distance.
            unique = {row[0].id: row for row in [*matches, *rows]}
            rows = sorted(list(unique.values())[:k], key=lambda row: row[1])
        return [
            {
                "id": precedent.id,
                "match_id": str(precedent.match_id) if precedent.match_id else None,
                "league": precedent.league,
                "movement_type": precedent.movement_type,
                "summary": precedent.summary,
                "similarity": round(1.0 - float(row_distance), 4),
                "created_at_iso": precedent.created_at.isoformat(),
            }
            for precedent, row_distance in rows
        ]


@mcp.tool()
def search_news(
    query: str,
    k: int = 5,
    match_id: str | None = None,
    league: str | None = None,
    since_iso: str | None = None,
    exclude_match_id: str | None = None,
) -> list[dict[str, Any]]:
    """Return the k news stories most similar to the query, from all matches by default."""
    if not query.strip():
        return []
    vector = embed_text(query, fast=get_settings().embedding_fast)
    distance = NewsItem.embedding.cosine_distance(vector)
    statement = select(NewsItem, distance).where(NewsItem.embedding.isnot(None))
    if match_id is not None:
        statement = statement.where(NewsItem.match_id == _parse_match_id(match_id))
    if league is not None:
        # Leaves out news without a match, whose league is unknown.
        statement = statement.join(Match, NewsItem.match_id == Match.id).where(
            Match.league == league
        )
    if since_iso is not None:
        statement = statement.where(NewsItem.published_at >= _parse_time(since_iso))
    if exclude_match_id is not None:
        # Unlike `!=`, this keeps news without a match.
        statement = statement.where(
            NewsItem.match_id.is_distinct_from(_parse_match_id(exclude_match_id))
        )

    with SessionLocal() as session:
        _search_all_rows(session)
        return [
            {
                "id": item.id,
                "match_id": str(item.match_id) if item.match_id else None,
                "source": item.source,
                "title": item.title,
                "body": item.body[:NEWS_BODY_CHARS],
                "url": item.url,
                "published_at_iso": item.published_at.isoformat(),
                "similarity": round(1.0 - float(row_distance), 4),
            }
            for item, row_distance in session.execute(statement.order_by(distance).limit(k))
        ]


if __name__ == "__main__":
    mcp.run()
