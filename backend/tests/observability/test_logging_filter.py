import logging

import httpx
import pytest

from app.core import context
from app.core.logging import FORMAT, ContextFilter
from app.main import create_app


def formatted() -> str:
    record = logging.LogRecord("odie", logging.INFO, __file__, 1, "hello", None, None)
    assert ContextFilter().filter(record)
    return logging.Formatter(FORMAT).format(record)


def test_ids_are_added() -> None:
    tokens = context.set_request_id("r1"), context.set_analysis_id("a1")
    try:
        assert formatted().endswith("INFO odie r1 a1 hello")
    finally:
        context.reset_request_id(tokens[0])
        context.reset_analysis_id(tokens[1])


def test_dashes_without_ids() -> None:
    assert formatted().endswith("INFO odie - - hello")


async def test_request_id_is_set_during_a_request() -> None:
    app = create_app()
    seen: list[str | None] = []

    @app.get("/seen")
    async def endpoint() -> None:
        seen.append(context.get_request_id())

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/seen", headers={"X-Request-ID": "req-1"})

    assert seen == ["req-1"] == [response.headers["X-Request-ID"]]
    assert context.get_request_id() is None


def test_app_sets_up_the_handler(capsys: pytest.CaptureFixture[str]) -> None:
    create_app()
    handlers = [
        handler
        for handler in logging.getLogger().handlers
        if any(isinstance(item, ContextFilter) for item in handler.filters)
    ]
    assert len(handlers) == 1
