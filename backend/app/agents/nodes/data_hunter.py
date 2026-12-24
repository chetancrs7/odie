"""Load the match, its odds and its news through the MCP server. No LLM."""

from app.agents.nodes._base import NodeResult, node
from app.agents.odds import measure_movement
from app.agents.state import OdyxState, market_group_of
from app.mcp_server.client import get_mcp_client

MAX_NEWS_ITEMS = 10

# Far above what one match collects. Movement and opening prices need the whole history.
MAX_TICKS = 2000


# If any call fails, all data is dropped, which routes the graph to no_signal.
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
    match_id, selection = state["match_id"], state["selection"]
    market_group = market_group_of(selection)

    client = await get_mcp_client()
    match_info = await client.get_match_info(match_id)
    odds_history = await client.get_odds_history(match_id, selection, limit=MAX_TICKS)
    market_ticks = await client.get_market_context_ticks(match_id, market_group, limit=MAX_TICKS)
    news_items = await client.get_team_news(match_id, limit=MAX_NEWS_ITEMS)

    movement = measure_movement(odds_history)
    moved = f"movement {movement.movement_pct:.1%}" if movement else "no movement data"
    return NodeResult(
        {
            "match_info": match_info,
            "odds_history": odds_history,
            "market_context_ticks": market_ticks,
            "news_items": news_items,
        },
        f"{len(odds_history)} ticks, {len(news_items)} news items, {moved}",
    )
