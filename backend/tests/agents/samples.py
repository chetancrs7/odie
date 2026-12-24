"""Sample data for the graph tests."""

from typing import Any

from app.agents.state import MatchInfo, NewsItemRef, OddsTickRef

MATCH_ID = "00000000-0000-0000-0000-000000000001"

MATCH_INFO = MatchInfo(
    id=MATCH_ID,
    external_id="test:1",
    league="EPL",
    home_team="Arsenal",
    away_team="Chelsea",
    kickoff_iso="2025-03-15T15:00:00+00:00",
    status="scheduled",
)

NEWS = NewsItemRef(
    id=11,
    source="BBC Sport",
    title="Chelsea striker ruled out",
    body="The striker misses the match with a hamstring injury.",
    url="https://example.com/news/1",
    published_at_iso="2025-03-15T09:30:00+00:00",
)


def make_ticks(
    prices: list[float], market: str = "1x2_home", bookmaker: str = "Pinnacle"
) -> list[OddsTickRef]:
    """Create one tick per price, an hour apart."""
    return [
        OddsTickRef(
            market=market,
            bookmaker=bookmaker,
            price=f"{price:.3f}",
            timestamp_iso=f"2025-03-15T{8 + index:02}:00:00+00:00",
            is_opening=index == 0,
            is_closing=False,
        )
        for index, price in enumerate(prices)
    ]


def make_data(home_prices: list[float]) -> dict[str, Any]:
    """Return what data_hunter loads for the home win of MATCH_INFO."""
    history = make_ticks(home_prices)
    return {
        "match_info": MATCH_INFO,
        "odds_history": history,
        "market_context_ticks": [
            *history,
            *make_ticks([3.6], "1x2_draw"),
            *make_ticks([4.2], "1x2_away"),
        ],
        "news_items": [NEWS],
    }
