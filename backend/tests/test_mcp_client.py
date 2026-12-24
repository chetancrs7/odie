"""Tests for the MCP client without a server, using the SDK's own result types."""

from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from typing import Any

import mcp
import mcp.client.stdio
import pytest
from mcp.types import CallToolResult, ListToolsResult, TextContent

from app.mcp_server import client as mcp_client
from app.mcp_server.client import OdyxMCPClient

TOOLS = [
    "get_match_info",
    "get_odds_history",
    "get_market_context_ticks",
    "get_team_news",
    "get_team_form",
    "search_precedents",
    "search_news",
]


@pytest.fixture(autouse=True)
def reset() -> Iterator[None]:
    mcp_client._reset_for_testing()
    yield
    mcp_client._reset_for_testing()


class FakeSession:
    """Replaces mcp.ClientSession."""

    result = CallToolResult(content=[])
    initialize_error: Exception | None = None
    calls: list[tuple[str, dict[str, Any]]] = []

    def __init__(self, *_: Any, **__: Any) -> None:
        FakeSession.calls = []

    async def __aenter__(self) -> "FakeSession":
        return self

    async def __aexit__(self, *_: Any) -> None:
        return None

    async def initialize(self) -> None:
        if self.initialize_error:
            raise self.initialize_error

    async def list_tools(self) -> ListToolsResult:
        return ListToolsResult(tools=[])

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
        self.calls.append((name, arguments))
        return self.result


@pytest.fixture
def transport(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Replace the subprocess and the session, and return a log of the subprocess."""
    log: list[str] = []

    @asynccontextmanager
    async def fake_stdio_client(params: Any) -> AsyncIterator[tuple[None, None]]:
        assert params.env["PYTHONPATH"] == str(mcp_client.BACKEND_DIR)
        log.append("started")
        try:
            yield None, None
        finally:
            log.append("stopped")

    monkeypatch.setattr(mcp.client.stdio, "stdio_client", fake_stdio_client)
    monkeypatch.setattr(mcp, "ClientSession", FakeSession)
    return log


async def call_with(monkeypatch: pytest.MonkeyPatch, result: CallToolResult) -> Any:
    monkeypatch.setattr(FakeSession, "result", result)
    async with OdyxMCPClient() as client:
        return await client.call_tool("get_match_info", match_id="x")


def text(value: str) -> TextContent:
    return TextContent(type="text", text=value)


async def test_call_tool_parses_json_text(
    transport: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert await call_with(monkeypatch, CallToolResult(content=[text('{"a":1}')])) == {"a": 1}
    assert FakeSession.calls == [("get_match_info", {"match_id": "x"})]
    assert transport == ["started", "stopped"]


async def test_call_tool_error_raises(
    transport: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    result = CallToolResult(content=[text("match x not found")], is_error=True)
    with pytest.raises(RuntimeError, match="'get_match_info' failed: match x not found"):
        await call_with(monkeypatch, result)


async def test_call_tool_prefers_structured_content(
    transport: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    result = CallToolResult(content=[text('{"a":1}')], structured_content={"a": 2})
    assert await call_with(monkeypatch, result) == {"a": 2}


async def test_call_tool_unwraps_lists(
    transport: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    result = CallToolResult.model_validate(
        {
            "content": [],
            "structuredContent": {"result": []},
            "_meta": {"fastmcp": {"wrap_result": True}},
        }
    )
    assert await call_with(monkeypatch, result) == []


async def test_call_tool_without_json(
    transport: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert await call_with(monkeypatch, CallToolResult(content=[])) is None
    with pytest.raises(RuntimeError, match="non-JSON"):
        await call_with(monkeypatch, CallToolResult(content=[text("hello")]))


async def test_call_before_entering_raises() -> None:
    with pytest.raises(RuntimeError, match="not entered"):
        await OdyxMCPClient().call_tool("get_match_info")
    with pytest.raises(RuntimeError, match="not entered"):
        await OdyxMCPClient().list_tools()


def test_high_level_wrappers_present() -> None:
    for name in TOOLS:
        assert hasattr(OdyxMCPClient, name)


async def test_singleton_init_get_close(transport: list[str]) -> None:
    client = await mcp_client.init_mcp_client()
    assert await mcp_client.init_mcp_client() is client
    assert await mcp_client.get_mcp_client() is client
    await mcp_client.close_mcp_client()
    assert transport == ["started", "stopped"]
    with pytest.raises(RuntimeError, match="not initialized"):
        await mcp_client.get_mcp_client()
    # Closing twice is harmless.
    await mcp_client.close_mcp_client()


async def test_failed_start_stops_the_server_and_can_be_repeated(
    transport: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(FakeSession, "initialize_error", TimeoutError())
    with pytest.raises(TimeoutError):
        await mcp_client.init_mcp_client()
    assert transport == ["started", "stopped"]
    monkeypatch.setattr(FakeSession, "initialize_error", None)
    await mcp_client.init_mcp_client()
    await mcp_client.close_mcp_client()


async def test_get_before_init_raises() -> None:
    with pytest.raises(RuntimeError, match="MCP client not initialized"):
        await mcp_client.get_mcp_client()


async def test_set_mcp_client_for_testing_overrides_singleton(transport: list[str]) -> None:
    fake = object()
    mcp_client.set_mcp_client_for_testing(fake)
    assert await mcp_client.get_mcp_client() is fake
    assert await mcp_client.init_mcp_client() is fake
    assert transport == []
    mcp_client._reset_for_testing()
    with pytest.raises(RuntimeError):
        await mcp_client.get_mcp_client()
