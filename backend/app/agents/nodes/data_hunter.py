"""Load the match, its odds and its news. No LLM."""

import asyncio
from typing import Any
from uuid import UUID

from sqlalchemy import select

from app.agents.nodes._base import NodeResult, node
from app.agents.odds import measure_movement
from app.agents.state import (
    MARKET_GROUPS,
    MatchInfo,
    NewsItemRef,
    OddsTickRef,
    OdyxState,
    market_group_of,
)
from app.db.models import Match, NewsItem, OddsTick
from app.db.session import SessionLocal

MAX_NEWS_ITEMS = 10


class DataError(Exception):
    """Raised when the requested match cannot be loaded."""


def _fetch_from_db(match_id: str, selection: str) -> dict[str, Any]:
    """Return match_info, odds_history, market_context_ticks and news_items.

    This is the seam that feat/mcp-server replaces with calls to MCP tools.
    """
    try:
        match_uuid = UUID(match_id)
    except ValueError as error:
        raise DataError("match_id is not a UUID") from error
    markets = MARKET_GROUPS[market_group_of(selection)]

    with SessionLocal() as session:
        match = session.get(Match, match_uuid)
        if match is None:
            raise DataError("match not found")
        ticks = session.scalars(
            select(OddsTick)
            .where(OddsTick.match_id == match_uuid, OddsTick.market.in_(markets))
            .order_by(OddsTick.timestamp, OddsTick.id)
        ).all()
        news = session.scalars(
            select(NewsItem)
            .where(NewsItem.match_id == match_uuid)
            .order_by(NewsItem.published_at.desc(), NewsItem.id)
            .limit(MAX_NEWS_ITEMS)
        ).all()

        market_ticks = [
            OddsTickRef(
                market=tick.market,
                bookmaker=tick.bookmaker,
                price=f"{tick.price:.3f}",
                timestamp_iso=tick.timestamp.isoformat(),
                is_opening=tick.is_opening,
                is_closing=tick.is_closing,
            )
            for tick in ticks
        ]
        return {
            "match_info": MatchInfo(
                id=str(match.id),
                external_id=match.external_id,
                league=match.league,
                home_team=match.home_team,
                away_team=match.away_team,
                kickoff_iso=match.kickoff_utc.isoformat(),
                status=match.status,
            ),
            # The market query already covers the selection, so it is not queried again.
            "odds_history": [tick for tick in market_ticks if tick["market"] == selection],
            "market_context_ticks": market_ticks,
            "news_items": [
                NewsItemRef(
                    id=item.id,
                    source=item.source,
                    title=item.title,
                    body=item.body,
                    url=item.url,
                    published_at_iso=item.published_at.isoformat(),
                )
                for item in news
            ],
        }


@node(
    "data_hunter",
    fallback={
        "match_info": None,
        "odds_history": [],
        "market_context_ticks": [],
        "news_items": [],
    },
)
async def run(state: OdyxState) -> NodeResult:
    data = await asyncio.to_thread(_fetch_from_db, state["match_id"], state["selection"])
    movement = measure_movement(data["odds_history"])
    moved = f"movement {movement.movement_pct:.1%}" if movement else "no movement data"
    summary = f"{len(data['odds_history'])} ticks, {len(data['news_items'])} news items, {moved}"
    return NodeResult(data, summary)
