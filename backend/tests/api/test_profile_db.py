"""Tests for the profile endpoints."""

from typing import Any
from uuid import UUID

import httpx
import pytest
from sqlalchemy import func, select

from app.core.auth import Principal
from app.db.models import Analysis, Notification, UserProfile, WatchlistItem
from app.db.session import SessionLocal
from tests.api.conftest import insert_analysis

pytestmark = pytest.mark.db

URL = "/api/v1/me/profile"
PROFILE = {
    "risk_appetite": "conservative",
    "bankroll_band": "small",
    "max_exposure_pct": 0.01,
    "books": ["Pinnacle", "Bet365"],
    "leagues": ["EPL"],
    "depth_default": "quick",
}
DEFAULTS = {
    "risk_appetite": "balanced",
    "bankroll_band": None,
    "max_exposure_pct": 0.02,
    "books": [],
    "leagues": [],
    "depth_default": "deep",
    "created_at_iso": None,
    "updated_at_iso": None,
}


def count(model: Any, user_id: str) -> int:
    with SessionLocal() as session:
        query = select(func.count()).select_from(model).where(model.user_id == user_id)
        return session.scalar(query) or 0


@pytest.mark.parametrize("method", ["GET", "PUT", "DELETE"])
async def test_only_signed_in_users_have_a_profile(
    client: httpx.AsyncClient, guest_headers: dict[str, str], method: str
) -> None:
    body = {"json": {}} if method == "PUT" else {}

    guest = await client.request(method, URL, headers=guest_headers, **body)
    assert (guest.status_code, guest.json()["error"]["code"]) == (403, "forbidden")

    nobody = await client.request(method, URL, **body)
    assert (nobody.status_code, nobody.json()["error"]["code"]) == (401, "unauthorized")


async def test_get_returns_defaults_and_saves_nothing(
    client: httpx.AsyncClient, as_user: Principal
) -> None:
    response = await client.get(URL)

    assert response.status_code == 200
    assert response.json() == {"user_id": as_user.subject, **DEFAULTS}
    assert count(UserProfile, as_user.subject) == 0


async def test_put_creates_a_profile(client: httpx.AsyncClient, as_user: Principal) -> None:
    response = await client.put(URL, json=PROFILE)

    saved = response.json()
    assert response.status_code == 200
    assert saved.items() >= PROFILE.items()
    assert saved["created_at_iso"].endswith("+00:00")
    assert (await client.get(URL)).json() == saved
    assert count(UserProfile, as_user.subject) == 1


async def test_put_replaces_the_whole_profile(
    client: httpx.AsyncClient, as_user: Principal
) -> None:
    first = (await client.put(URL, json=PROFILE)).json()
    second = (await client.put(URL, json={"risk_appetite": "aggressive"})).json()

    assert second["risk_appetite"] == "aggressive"
    # Left out, so back to the default
    assert second["books"] == [] and second["max_exposure_pct"] == 0.02
    assert second["created_at_iso"] == first["created_at_iso"]
    assert second["updated_at_iso"] > first["updated_at_iso"]
    assert (await client.get(URL)).json() == second
    assert count(UserProfile, as_user.subject) == 1


@pytest.mark.parametrize("body", [{"risk_appetite": "reckless"}, {"max_exposure_pct": 1.0}])
async def test_put_rejects_invalid_values(
    client: httpx.AsyncClient, as_user: Principal, body: dict[str, Any]
) -> None:
    response = await client.put(URL, json=body)

    assert (response.status_code, response.json()["error"]["code"]) == (422, "validation_error")
    assert count(UserProfile, as_user.subject) == 0


async def test_delete_can_be_repeated(client: httpx.AsyncClient, as_user: Principal) -> None:
    await client.put(URL, json=PROFILE)

    for _ in range(2):
        response = await client.delete(URL)
        assert (response.status_code, response.content) == (204, b"")
        assert count(UserProfile, as_user.subject) == 0
    assert (await client.get(URL)).json() == {"user_id": as_user.subject, **DEFAULTS}


async def test_delete_removes_the_watchlist_and_keeps_analyses(
    client: httpx.AsyncClient, as_user: Principal, seeded_match: dict[str, Any]
) -> None:
    user_id = as_user.subject
    other = "test-user-profile-2"
    await client.put(URL, json=PROFILE)
    insert_analysis(seeded_match["match_id"], user_id)
    with SessionLocal() as session:
        session.add(UserProfile(user_id=other))
        session.flush()
        match_id = UUID(seeded_match["match_id"])
        for owner in (user_id, other):
            session.add(WatchlistItem(user_id=owner, match_id=match_id, market="1x2_home"))
        session.add(Notification(user_id=user_id, type="watchlist_move", payload={}))
        session.commit()

    assert (await client.delete(URL)).status_code == 204

    assert count(WatchlistItem, user_id) == count(Notification, user_id) == 0
    assert count(Analysis, user_id) == 1
    assert count(UserProfile, other) == count(WatchlistItem, other) == 1
