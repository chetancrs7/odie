"""Tests for POST /internal/refresh-board."""

from typing import Any

import httpx
import pytest

from app.core.config import get_settings
from app.services import board_refresh

pytestmark = pytest.mark.db

URL = "/api/v1/internal/refresh-board"
SUMMARY = {
    "window_hours": 24,
    "max_matches": 8,
    "matches_found": 3,
    "matches_analyzed": 2,
    "analyses_created": 2,
    "alerts_fired": 1,
    "notifications_inserted": 1,
    "skipped_fresh": 1,
    "ingested": {"mode": "synthetic"},
    "errors": ["one"],
    "duration_ms": 5,
}


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    async def refresh(**fields: Any) -> dict[str, Any]:
        calls.append(fields)
        return SUMMARY

    monkeypatch.setattr(board_refresh, "refresh_board", refresh)
    return calls


@pytest.fixture
def token() -> dict[str, str]:
    return {"X-Internal-Token": get_settings().internal_api_token.get_secret_value()}


async def test_needs_the_internal_token(
    client: httpx.AsyncClient, guest_headers: dict[str, str], calls: list[dict[str, Any]]
) -> None:
    for headers in ({}, guest_headers, {"X-Internal-Token": "wrong"}):
        assert (await client.post(URL, json={}, headers=headers)).status_code == 401
    assert calls == []


async def test_refresh(
    client: httpx.AsyncClient, token: dict[str, str], calls: list[dict[str, Any]]
) -> None:
    for body in ({"json": {}}, {}):
        response = await client.post(URL, headers=token, **body)  # type: ignore[arg-type]
        assert (response.status_code, response.json()) == (200, SUMMARY)
    settings = get_settings()
    defaults = {
        "window_hours": settings.board_refresh_window_hours,
        "max_matches": settings.board_refresh_max_matches,
        "force_synthetic": False,
        "skip_ingest": False,
    }
    assert calls == [defaults, defaults]

    fields = {"window_hours": 5, "max_matches": 2, "force_synthetic": True, "skip_ingest": True}
    await client.post(URL, json=fields, headers=token)
    assert calls[-1] == fields


async def test_invalid_body(
    client: httpx.AsyncClient, token: dict[str, str], calls: list[dict[str, Any]]
) -> None:
    response = await client.post(URL, json={"window_hours": 0}, headers=token)
    assert response.status_code == 422
    assert calls == []
