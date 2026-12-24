"""Fixtures that replace the MCP client of the graph nodes."""

from collections.abc import Callable, Iterator
from typing import Any

import pytest

from app.mcp_server.client import _reset_for_testing, set_mcp_client_for_testing
from tests.agents.mock_mcp import MockMCPClient, make_default_mock


@pytest.fixture
def mcp_client() -> Iterator[MockMCPClient]:
    """Give the nodes the default mock client."""
    client = make_default_mock()
    set_mcp_client_for_testing(client)
    yield client
    _reset_for_testing()


@pytest.fixture
def mcp_client_factory() -> Iterator[Callable[..., MockMCPClient]]:
    """Return a function that builds a mock client and gives it to the nodes."""

    def build(**data: Any) -> MockMCPClient:
        client = MockMCPClient(**data)
        set_mcp_client_for_testing(client)
        return client

    yield build
    _reset_for_testing()
