"""Tests for the security headers, on the real app with a few extra routes."""

import asyncio
from collections.abc import AsyncIterator, Iterator

import httpx
import pytest
from fastapi import FastAPI, Response
from fastapi.responses import StreamingResponse

from app.core.config import get_settings
from app.core.security_headers import SECURITY_HEADERS, SecurityHeadersMiddleware
from app.main import create_app


@pytest.fixture
def app() -> Iterator[FastAPI]:
    app = create_app()

    @app.get("/api/v1/foo/stream")
    async def stream() -> StreamingResponse:
        async def events() -> AsyncIterator[str]:
            yield "data: 1\n\n"
            yield "data: 2\n\n"

        return StreamingResponse(
            events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
        )

    @app.get("/broken")
    async def broken() -> None:
        raise ValueError("boom")

    @app.get("/api/v1/own")
    async def own(response: Response) -> None:
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["Cache-Control"] = "max-age=60"

    yield app


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest.mark.parametrize(
    ("path", "status", "cache_control"),
    [
        ("/", 200, None),
        ("/docs", 200, None),
        ("/api/v1/healthz", 200, "no-store"),
        ("/api/v1/me", 401, "no-store"),
        ("/api/v1/unknown", 404, "no-store"),
        ("/unknown", 404, None),
        ("/broken", 500, None),
        ("/api/v1/foo/stream", 200, "no-cache"),
    ],
)
async def test_headers(
    client: httpx.AsyncClient, path: str, status: int, cache_control: str | None
) -> None:
    response = await client.get(path, headers={"Origin": "http://localhost:5173"})
    assert response.status_code == status
    for name, value in SECURITY_HEADERS.items():
        assert response.headers.get_list(name) == [value]
    assert response.headers.get("Cache-Control") == cache_control
    assert "Strict-Transport-Security" not in response.headers
    assert "Content-Security-Policy" not in response.headers
    # The other two middlewares still do their part.
    assert response.headers["X-Request-ID"]
    assert response.headers["Access-Control-Allow-Origin"] == "http://localhost:5173"


async def test_hsts_only_in_production(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "app_env", "production")
    response = await client.get("/")
    assert response.headers["Strict-Transport-Security"] == "max-age=31536000; includeSubDomains"


async def test_existing_headers_are_kept(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/own")
    assert response.headers.get_list("X-Frame-Options") == ["SAMEORIGIN"]
    assert response.headers.get_list("Cache-Control") == ["max-age=60"]


async def test_streams_are_not_held_back() -> None:
    """The first event must arrive before the second one is made."""
    release = asyncio.Event()
    sent: list[bytes] = []

    async def inner(scope, receive, send) -> None:  # type: ignore[no-untyped-def]
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"1", "more_body": True})
        await release.wait()
        await send({"type": "http.response.body", "body": b"2"})

    async def send(message) -> None:  # type: ignore[no-untyped-def]
        sent.append(message.get("body", b"start"))

    scope = {"type": "http", "path": "/api/v1/analyze/stream"}
    task = asyncio.create_task(SecurityHeadersMiddleware(inner)(scope, None, send))  # type: ignore[arg-type]
    await asyncio.sleep(0)
    assert sent == [b"start", b"1"]
    release.set()
    await task
    assert sent[-1] == b"2"


async def test_browsers_may_patch(client: httpx.AsyncClient) -> None:
    """`PATCH /watchlist/{id}` exists, so the preflight request must allow it."""
    response = await client.options(
        "/api/v1/watchlist/1",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "PATCH"},
    )
    assert response.status_code == 200
    assert "PATCH" in response.headers["Access-Control-Allow-Methods"]
