"""Start the real MCP server as a subprocess and call it. Runs only with RUN_MCP_TESTS=1."""

import asyncio
import os
from collections.abc import Iterator
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.db.models import Match
from app.db.session import SessionLocal
from app.mcp_server.client import OdyxMCPClient
from tests.test_mcp_client import TOOLS

pytestmark = [
    pytest.mark.mcp,
    pytest.mark.db,
    pytest.mark.skipif(os.getenv("RUN_MCP_TESTS") != "1", reason="RUN_MCP_TESTS is not 1"),
]


@pytest.fixture
def match_id(db_available: None) -> Iterator[str]:
    """Insert a match for real, because the server has its own connection. Deleted afterwards."""
    with SessionLocal.begin() as session:
        match = Match(
            external_id=f"test:{uuid4()}",
            league="EPL",
            home_team="Arsenal",
            away_team="Chelsea",
            kickoff_utc=datetime(2025, 3, 15, 15, tzinfo=UTC),
        )
        session.add(match)
        session.flush()
        identifier = match.id
    yield str(identifier)
    with SessionLocal.begin() as session:
        session.delete(session.get_one(Match, identifier))


async def test_errors_leave_the_client_unwrapped(match_id: str) -> None:
    with pytest.raises(RuntimeError, match="invalid match_id: nope"):
        async with asyncio.timeout(60), OdyxMCPClient() as client:
            await client.get_match_info("nope")
    with pytest.raises(TimeoutError, match="no answer"):
        async with asyncio.timeout(60), OdyxMCPClient(timeout_seconds=0):
            pass


async def test_real_server(match_id: str) -> None:
    async with asyncio.timeout(60), OdyxMCPClient() as client:
        tools = await client.list_tools()
        assert sorted(tool["name"] for tool in tools) == sorted(TOOLS)
        assert all(tool["description"] for tool in tools)

        info = await client.get_match_info(match_id)
        assert info["home_team"] == "Arsenal"
        # Empty lists and dicts with found=False must survive the protocol.
        assert await client.get_odds_history(match_id, "1x2_home") == []
        assert await client.get_market_context_ticks(match_id, "1x2") == []
        assert await client.get_team_news(match_id) == []
        assert (await client.get_team_form("Nobody", 0))["found"] is False
        assert isinstance(await client.search_precedents("sharp move", k=2), list)

        assert isinstance(await client.search_news("injury", k=2, league="EPL"), list)

        with pytest.raises(RuntimeError, match="invalid match_id: nope"):
            await client.get_match_info("nope")
        with pytest.raises(RuntimeError, match="no_such_tool"):
            await client.call_tool("no_such_tool")
        # The session still works after errors.
        assert (await client.get_match_info(match_id))["id"] == match_id
