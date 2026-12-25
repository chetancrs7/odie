"""Tests for the watchlist endpoints."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select

from app.core.auth import Principal, get_current_principal
from app.db.models import Notification, UserProfile, WatchlistItem
from app.db.session import SessionLocal
from tests.api.conftest import insert_analysis, set_created_at

pytestmark = pytest.mark.db

URL = "/api/v1/watchlist"
Headers = dict[str, str]
SeededMatch = dict[str, Any]


@pytest.fixture
def switch_user(app: FastAPI, as_user: Principal) -> Callable[[str], None]:
    def switch(number: str) -> None:
        user = Principal(f"test-user-profile-{number}", False, ["user"], "oidc")
        app.dependency_overrides[get_current_principal] = lambda: user

    return switch


async def add(client: httpx.AsyncClient, match: SeededMatch, **fields: Any) -> dict[str, Any]:
    body = {"match_id": match["match_id"], "market": "1x2_home", **fields}
    response = await client.post(URL, json=body)
    assert response.status_code == 201
    result: dict[str, Any] = response.json()
    return result


def stored(item_id: int) -> WatchlistItem | None:
    with SessionLocal() as session:
        return session.get(WatchlistItem, item_id)


async def test_only_for_signed_in_users(
    client: httpx.AsyncClient, guest_headers: Headers, seeded_match: SeededMatch
) -> None:
    body = {"match_id": seeded_match["match_id"], "market": "1x2_home"}
    for headers, status in ((guest_headers, 403), ({}, 401)):
        assert (await client.get(URL, headers=headers)).status_code == status
        assert (await client.post(URL, json=body, headers=headers)).status_code == status
        assert (await client.patch(f"{URL}/1", json={}, headers=headers)).status_code == status
        assert (await client.delete(f"{URL}/1", headers=headers)).status_code == status


async def test_empty_watchlist(client: httpx.AsyncClient, as_user: Principal) -> None:
    response = await client.get(URL)
    assert response.json() == {"items": [], "total": 0, "unread_notifications": 0}


async def test_add_item(
    client: httpx.AsyncClient, as_user: Principal, seeded_match: SeededMatch
) -> None:
    item = await add(client, seeded_match, threshold_pct=0.05, alert_on_verdict=True)

    assert item["match_label"] == "Test Home vs Test Away"
    assert (item["league"], item["market"]) == ("EPL", "1x2_home")
    assert datetime.fromisoformat(item["kickoff_iso"]) == seeded_match["kickoff"]
    # The best of the latest prices, 1.900 and 1.950
    assert (item["current_best_odds"], item["opening_price"]) == ("1.950", "2.000")
    assert item["movement_pct"] == -2.5
    assert item["latest_verdict"] is item["last_notified_at_iso"] is None
    assert stored(item["id"]) is not None
    with SessionLocal() as session:
        profile = session.get_one(UserProfile, as_user.subject)
    assert (profile.risk_appetite, float(profile.max_exposure_pct)) == ("balanced", 0.02)
    assert (await client.get(URL)).json()["items"] == [item]


async def test_existing_profile_is_kept(
    client: httpx.AsyncClient, as_user: Principal, seeded_match: SeededMatch
) -> None:
    await client.put("/api/v1/me/profile", json={"risk_appetite": "aggressive"})
    await add(client, seeded_match)
    profile = (await client.get("/api/v1/me/profile")).json()
    assert profile["risk_appetite"] == "aggressive"


async def test_duplicate(
    client: httpx.AsyncClient, as_user: Principal, seeded_match: SeededMatch
) -> None:
    item = await add(client, seeded_match)
    body = {"match_id": seeded_match["match_id"], "market": "1x2_home", "threshold_pct": 0.1}
    response = await client.post(URL, json=body)

    assert response.status_code == 409
    error = response.json()["error"]
    assert (error["code"], error["details"]) == ("conflict", {"watchlist_id": item["id"]})
    row = stored(item["id"])
    assert row is not None and float(row.threshold_pct) == 0.05


async def test_invalid_items(
    client: httpx.AsyncClient, as_user: Principal, seeded_match: SeededMatch
) -> None:
    missing = await client.post(URL, json={"match_id": str(uuid4()), "market": "1x2_home"})
    assert (missing.status_code, missing.json()["error"]["code"]) == (404, "not_found")
    body = {"match_id": seeded_match["match_id"], "market": "nope"}
    invalid = await client.post(URL, json=body)
    assert (invalid.status_code, invalid.json()["error"]["code"]) == (422, "validation_error")


async def test_list_is_enriched(
    client: httpx.AsyncClient, as_user: Principal, seeded_match: SeededMatch
) -> None:
    match_id = seeded_match["match_id"]
    home = await add(client, seeded_match)
    without_odds = await add(client, seeded_match, market="btts_yes")
    older = insert_analysis(match_id, "system", verdict="WAIT")
    set_created_at(older, datetime.now(UTC) - timedelta(hours=1))
    latest = insert_analysis(match_id, "system")
    # Neither someone's own analysis nor one of another market counts.
    insert_analysis(match_id, as_user.subject, verdict="NO_SIGNAL")
    insert_analysis(match_id, "system", market="1x2_draw", verdict="NO_SIGNAL")

    body = (await client.get(URL)).json()

    assert body["total"] == 2
    assert [item["id"] for item in body["items"]] == [without_odds["id"], home["id"]]
    empty, item = body["items"]
    assert (item["latest_analysis_id"], item["latest_verdict"]) == (latest, "VALUE")
    assert (item["latest_confidence"], item["latest_ev_pct"]) == (0.72, 3.4)
    assert item["latest_share_token"] and item["latest_analysis_at_iso"]
    assert empty["current_best_odds"] is empty["movement_pct"] is empty["latest_verdict"] is None


async def test_update(
    client: httpx.AsyncClient, as_user: Principal, seeded_match: SeededMatch
) -> None:
    item = await add(client, seeded_match)
    url = f"{URL}/{item['id']}"

    response = await client.patch(url, json={"threshold_pct": 0.08})
    assert response.json() == {**item, "threshold_pct": 0.08}
    response = await client.patch(url, json={"alert_on_verdict": False})
    assert response.json() == {**item, "threshold_pct": 0.08, "alert_on_verdict": False}
    row = stored(item["id"])
    assert row is not None and float(row.threshold_pct) == 0.08

    immutable = await client.patch(url, json={"match_id": seeded_match["match_id"]})
    assert immutable.status_code == 422


async def test_delete_keeps_notifications(
    client: httpx.AsyncClient, as_user: Principal, seeded_match: SeededMatch
) -> None:
    item = await add(client, seeded_match)
    with SessionLocal() as session:
        session.add(Notification(user_id=as_user.subject, type="watchlist_move", payload={}))
        session.commit()
    assert (await client.get(URL)).json()["unread_notifications"] == 1

    for _ in range(2):
        response = await client.delete(f"{URL}/{item['id']}")
        assert (response.status_code, response.content) == (204, b"")
    assert stored(item["id"]) is None
    with SessionLocal() as session:
        query = select(func.count()).select_from(Notification).filter_by(user_id=as_user.subject)
        assert session.scalar(query) == 1


async def test_items_of_others(
    client: httpx.AsyncClient, switch_user: Callable[[str], None], seeded_match: SeededMatch
) -> None:
    item = await add(client, seeded_match)
    switch_user("2")

    assert (await client.get(URL)).json()["items"] == []
    response = await client.patch(f"{URL}/{item['id']}", json={"threshold_pct": 0.1})
    assert response.status_code == 404
    # The same answer as for an item that does not exist
    assert (await client.delete(f"{URL}/{item['id']}")).status_code == 204
    row = stored(item["id"])
    assert row is not None and float(row.threshold_pct) == 0.05
    # Both can watch the same market.
    assert (await add(client, seeded_match))["id"] != item["id"]
