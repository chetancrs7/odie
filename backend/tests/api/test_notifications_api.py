"""Tests for the notification endpoints."""

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest

from app.core.auth import Principal
from app.db.models import Notification, UserProfile
from app.db.session import SessionLocal

pytestmark = pytest.mark.db

URL = "/api/v1/notifications"
OTHER = "test-user-profile-2"


def insert(user_id: str, *read: bool) -> list[int]:
    """Save one notification per value, each older than the one before, and return the IDs."""
    now = datetime.now(UTC)
    with SessionLocal() as session:
        if session.get(UserProfile, user_id) is None:
            session.add(UserProfile(user_id=user_id))
            session.flush()
        rows = [
            Notification(
                user_id=user_id,
                type="watchlist_move",
                payload={"movement_pct": -2.5},
                read=value,
                created_at=now - timedelta(minutes=minutes),
            )
            for minutes, value in enumerate(read)
        ]
        session.add_all(rows)
        session.commit()
        return [row.id for row in rows]


async def listed(client: httpx.AsyncClient, **params: Any) -> tuple[list[int], int, int]:
    body = (await client.get(URL, params=params)).json()
    return [item["id"] for item in body["items"]], body["total"], body["unread_count"]


async def test_only_for_signed_in_users(
    client: httpx.AsyncClient, guest_headers: dict[str, str]
) -> None:
    for headers, status in ((guest_headers, 403), ({}, 401)):
        for method, path in (
            ("GET", ""),
            ("POST", "/1/read"),
            ("POST", "/read-all"),
            ("DELETE", "/1"),
        ):
            response = await client.request(method, URL + path, headers=headers)
            assert response.status_code == status


async def test_list(client: httpx.AsyncClient, as_user: Principal) -> None:
    assert await listed(client) == ([], 0, 0)
    first, second, third = insert(as_user.subject, True, False, True)
    insert(OTHER, False)

    assert await listed(client) == ([first, second, third], 3, 1)
    assert await listed(client, read=False) == ([second], 1, 1)
    assert await listed(client, read=True) == ([first, third], 2, 1)
    assert await listed(client, limit=2) == ([first, second], 3, 1)
    assert await listed(client, limit=2, offset=2) == ([third], 3, 1)
    assert (await client.get(URL, params={"limit": 101})).status_code == 422
    item = (await client.get(URL)).json()["items"][0]
    assert (item["type"], item["payload"]) == ("watchlist_move", {"movement_pct": -2.5})


async def test_mark_read(client: httpx.AsyncClient, as_user: Principal) -> None:
    first, second = insert(as_user.subject, False, False)
    for _ in range(2):
        response = await client.post(f"{URL}/{first}/read")
        assert response.status_code == 200
        assert (response.json()["id"], response.json()["read"]) == (first, True)
    assert await listed(client, read=False) == ([second], 1, 1)


async def test_read_all(client: httpx.AsyncClient, as_user: Principal) -> None:
    insert(as_user.subject, False, False, False, True)
    [other] = insert(OTHER, False)
    for updated in (3, 0):
        assert (await client.post(f"{URL}/read-all")).json() == {"updated": updated}
    with SessionLocal() as session:
        assert session.get_one(Notification, other).read is False


async def test_delete(client: httpx.AsyncClient, as_user: Principal) -> None:
    [first] = insert(as_user.subject, False)
    for _ in range(2):
        response = await client.delete(f"{URL}/{first}")
        assert (response.status_code, response.content) == (204, b"")
    assert await listed(client) == ([], 0, 0)


async def test_notifications_of_others(client: httpx.AsyncClient, as_user: Principal) -> None:
    [other] = insert(OTHER, False)
    assert (await client.post(f"{URL}/{other}/read")).status_code == 404
    # The same answer as for a notification that does not exist
    assert (await client.delete(f"{URL}/{other}")).status_code == 204
    with SessionLocal() as session:
        assert session.get_one(Notification, other).read is False
