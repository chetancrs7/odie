"""Client for the Odie MCP server, which it starts as a subprocess and talks to over stdio.

It uses the `mcp` SDK directly and keeps one session open. MultiServerMCPClient from
langchain-mcp-adapters opens a session, and so starts a server process, for every call. That
takes seconds here. The adapter would be the better choice for letting an LLM pick tools.
"""

import asyncio
import json
import os
import sys
from contextlib import AsyncExitStack
from pathlib import Path
from types import TracebackType
from typing import Any

from app.agents.observability.tracing import mcp_span
from app.core.config import get_settings

BACKEND_DIR = Path(__file__).resolve().parents[2]

# Generous, because the first precedent search may have to load the embedding model.
CALL_TIMEOUT_SECONDS = 60


class OdyxMCPClient:
    """Async client for the Odie MCP server over stdio.

    Enter and exit it in the same task, which the SDK requires.
    """

    def __init__(self, *, timeout_seconds: int = 20) -> None:
        self._timeout_seconds = timeout_seconds
        self._stack: AsyncExitStack | None = None
        self._session: Any = None

    async def __aenter__(self) -> "OdyxMCPClient":
        # Imported here to keep commands that never start the server fast.
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        params = StdioServerParameters(
            command=sys.executable,
            args=[str(BACKEND_DIR / "scripts" / "mcp_entrypoint.py")],
            # The SDK passes on only a few variables by default, without DATABASE_URL.
            env={**os.environ, "PYTHONPATH": str(BACKEND_DIR)},
        )
        stack = AsyncExitStack()
        try:
            read, write = await stack.enter_async_context(stdio_client(params))
            session = await stack.enter_async_context(
                ClientSession(read, write, read_timeout_seconds=CALL_TIMEOUT_SECONDS)
            )
            try:
                async with asyncio.timeout(self._timeout_seconds):
                    await session.initialize()
            except TimeoutError as error:
                message = f"no answer from the server within {self._timeout_seconds} s"
                raise TimeoutError(message) from error
        except BaseException:
            # Stops the subprocess, for example after a timeout.
            await stack.aclose()
            raise
        self._stack, self._session = stack, session
        tools = await self.list_tools()
        print(
            f"[mcp] connected; tools={len(tools)}; EMBEDDING_FAST={get_settings().embedding_fast}",
            file=sys.stderr,
        )
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        stack, self._stack, self._session = self._stack, None, None
        if stack is not None:
            # Not given the exception, which the SDK would wrap in an ExceptionGroup.
            await stack.aclose()

    def _entered_session(self) -> Any:
        if self._session is None:
            raise RuntimeError(
                "MCP client is not entered — use 'async with OdyxMCPClient() as client'"
            )
        return self._session

    async def list_tools(self) -> list[dict[str, str]]:
        """Return the name and description of every tool."""
        response = await self._entered_session().list_tools()
        return [
            {"name": tool.name, "description": tool.description or ""} for tool in response.tools
        ]

    async def call_tool(self, name: str, **arguments: Any) -> Any:
        """Call a tool and return its result. Raises RuntimeError if the tool fails."""
        with mcp_span(name, {"args": arguments}) as span:
            try:
                result = await self._call_tool(name, arguments)
            except Exception as error:
                span.update(level="ERROR", status_message=str(error)[:500])
                raise
            # Only the size: the nodes' spans hold the data already.
            span.update(output={"ok": True, "n_chars": len(str(result))})
            return result

    async def _call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        result = await self._entered_session().call_tool(name, arguments=arguments)
        texts = [item.text for item in result.content if hasattr(item, "text")]
        if result.is_error:
            raise RuntimeError(f"MCP tool '{name}' failed: {' '.join(texts)}")

        structured = result.structured_content
        if structured is not None:
            # Structured content must be an object, so FastMCP sends a list as {"result": [...]}.
            wrapped = (result.meta or {}).get("fastmcp", {}).get("wrap_result")
            return structured["result"] if wrapped else structured
        if not result.content:
            return None
        if not texts:
            raise RuntimeError(f"MCP tool '{name}' returned unexpected content")
        try:
            return json.loads(texts[0])
        except json.JSONDecodeError as error:
            raise RuntimeError(f"MCP tool '{name}' returned non-JSON: {texts[0][:200]}") from error

    async def get_match_info(self, match_id: str) -> dict[str, Any]:
        result: dict[str, Any] = await self.call_tool("get_match_info", match_id=match_id)
        return result

    async def get_odds_history(
        self, match_id: str, market: str, limit: int = 50
    ) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = await self.call_tool(
            "get_odds_history", match_id=match_id, market=market, limit=limit
        )
        return result

    async def get_market_context_ticks(
        self, match_id: str, market_group: str, limit: int = 50
    ) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = await self.call_tool(
            "get_market_context_ticks", match_id=match_id, market_group=market_group, limit=limit
        )
        return result

    async def get_team_news(self, match_id: str, limit: int = 10) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = await self.call_tool(
            "get_team_news", match_id=match_id, limit=limit
        )
        return result

    async def get_team_form(self, team_name: str, league_code: int) -> dict[str, Any]:
        result: dict[str, Any] = await self.call_tool(
            "get_team_form", team_name=team_name, league_code=league_code
        )
        return result

    async def search_precedents(
        self,
        query: str,
        k: int = 5,
        movement_type: str | None = None,
        league: str | None = None,
        keyword: str | None = None,
    ) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = await self.call_tool(
            "search_precedents",
            query=query,
            k=k,
            movement_type=movement_type,
            league=league,
            keyword=keyword,
        )
        return result

    async def search_news(
        self,
        query: str,
        k: int = 5,
        match_id: str | None = None,
        league: str | None = None,
        since_iso: str | None = None,
        exclude_match_id: str | None = None,
    ) -> list[dict[str, Any]]:
        filters = {
            "match_id": match_id,
            "league": league,
            "since_iso": since_iso,
            "exclude_match_id": exclude_match_id,
        }
        given = {name: value for name, value in filters.items() if value is not None}
        result: list[dict[str, Any]] = await self.call_tool(
            "search_news", query=query, k=k, **given
        )
        return result


# The client that the graph nodes share, and the fake that replaces it in tests.
_CLIENT: OdyxMCPClient | None = None
_FAKE_CLIENT: Any = None


async def init_mcp_client(timeout_seconds: int | None = None) -> Any:
    """Start the shared client, or return it if it is already running."""
    global _CLIENT
    if _FAKE_CLIENT is not None:
        return _FAKE_CLIENT
    if _CLIENT is None:
        timeout = timeout_seconds or get_settings().mcp_startup_timeout_seconds
        client = OdyxMCPClient(timeout_seconds=timeout)
        await client.__aenter__()
        # Only now, so that a failed start can be tried again.
        _CLIENT = client
    return _CLIENT


async def get_mcp_client() -> Any:
    """Return the shared client. Raises RuntimeError if it is not running."""
    if _FAKE_CLIENT is not None:
        return _FAKE_CLIENT
    if _CLIENT is None:
        raise RuntimeError("MCP client not initialized. Call init_mcp_client() first.")
    return _CLIENT


async def close_mcp_client() -> None:
    """Stop the shared client and its server, if running. Call it in the task that started it."""
    global _CLIENT
    client, _CLIENT = _CLIENT, None
    if client is not None:
        await client.__aexit__(None, None, None)


def set_mcp_client_for_testing(fake: Any) -> None:
    """Replace the shared client with a fake. Pass None to remove it."""
    global _FAKE_CLIENT
    _FAKE_CLIENT = fake


def _reset_for_testing() -> None:
    """Forget both clients."""
    global _CLIENT, _FAKE_CLIENT
    _CLIENT = None
    _FAKE_CLIENT = None
