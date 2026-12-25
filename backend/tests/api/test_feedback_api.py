"""Tests for the feedback endpoints."""

from collections.abc import Callable
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app.core.auth import Principal, get_current_principal
from app.db.models import Feedback
from app.db.session import SessionLocal
from tests.api.conftest import insert_analysis

pytestmark = pytest.mark.db

OWNER = "test-user-feedback-1"
OTHER = "test-user-feedback-2"

SignIn = Callable[[str], None]


@pytest.fixture
def sign_in(app: FastAPI) -> SignIn:
    """Make the following requests come from the given user."""

    def sign_in(subject: str) -> None:
        user = Principal(subject=subject, is_guest=False, roles=["user"], token_type="oidc")
        app.dependency_overrides[get_current_principal] = lambda: user

    return sign_in


@pytest.fixture
def owned_analysis(seeded_match: dict[str, Any]) -> str:
    """The match deletes its analyses, and with them the feedback, after the test."""
    return insert_analysis(seeded_match["match_id"], OWNER)


@pytest.fixture
def system_analysis(seeded_match: dict[str, Any]) -> str:
    return insert_analysis(seeded_match["match_id"], "system")


def url(analysis_id: str) -> str:
    return f"/api/v1/analyses/{analysis_id}/feedback"


def load(analysis_id: str) -> list[Feedback]:
    query = select(Feedback).filter_by(analysis_id=UUID(analysis_id)).order_by(Feedback.user_id)
    with SessionLocal() as session:
        return list(session.scalars(query))


@pytest.mark.parametrize("method", ["POST", "GET", "DELETE"])
async def test_feedback_needs_a_signed_in_user(
    client: httpx.AsyncClient, guest_headers: dict[str, str], system_analysis: str, method: str
) -> None:
    body = {"json": {"useful": True}} if method == "POST" else {}
    for headers, status in ((guest_headers, 403), ({}, 401)):
        response = await client.request(
            method,
            url(system_analysis),
            headers=headers,
            **body,  # type: ignore[arg-type]
        )
        assert response.status_code == status
    assert load(system_analysis) == []


async def test_post_feedback_owner_creates(
    client: httpx.AsyncClient, sign_in: SignIn, owned_analysis: str
) -> None:
    sign_in(OWNER)
    body = {"useful": True, "verdict_right": False, "note": " good analysis "}
    response = await client.post(url(owned_analysis), json=body)

    assert response.status_code == 200
    [row] = load(owned_analysis)
    assert response.json() == {
        "id": row.id,
        "analysis_id": owned_analysis,
        "user_id": OWNER,
        "useful": True,
        "verdict_right": False,
        "note": "good analysis",
        "created_at_iso": row.created_at.isoformat(),
    }


async def test_post_feedback_upserts_same_row(
    client: httpx.AsyncClient, sign_in: SignIn, owned_analysis: str
) -> None:
    sign_in(OWNER)
    body = {"useful": True, "verdict_right": True, "note": "good"}
    first = (await client.post(url(owned_analysis), json=body)).json()
    response = await client.post(url(owned_analysis), json={"useful": False})

    assert response.status_code == 200
    changes = {"useful": False, "verdict_right": None, "note": None}
    assert response.json() == {**first, **changes}
    [row] = load(owned_analysis)
    assert (row.useful, row.verdict_right, row.note) == (False, None, None)


@pytest.mark.parametrize("owner", ["system", None])
async def test_public_analyses_take_feedback_from_every_user(
    client: httpx.AsyncClient, sign_in: SignIn, seeded_match: dict[str, Any], owner: str | None
) -> None:
    analysis_id = insert_analysis(seeded_match["match_id"], owner)
    for user in (OWNER, OTHER):
        sign_in(user)
        response = await client.post(url(analysis_id), json={"useful": user == OWNER})
        assert response.status_code == 200

    assert [(row.user_id, row.useful) for row in load(analysis_id)] == [
        (OWNER, True),
        (OTHER, False),
    ]


async def test_inaccessible_analysis_looks_missing(
    client: httpx.AsyncClient, sign_in: SignIn, owned_analysis: str
) -> None:
    sign_in(OWNER)
    await client.post(url(owned_analysis), json={"useful": True})

    sign_in(OTHER)
    for analysis_id in (owned_analysis, str(uuid4())):
        for response in (
            await client.post(url(analysis_id), json={"useful": False}),
            await client.get(url(analysis_id)),
            await client.delete(url(analysis_id)),
        ):
            assert response.status_code == 404
            assert response.json()["error"]["code"] == "not_found"
            assert response.json()["error"]["message"] == "analysis not found"
    assert [(row.user_id, row.useful) for row in load(owned_analysis)] == [(OWNER, True)]


async def test_get_feedback_returns_own(
    client: httpx.AsyncClient, sign_in: SignIn, system_analysis: str
) -> None:
    sign_in(OWNER)
    assert (await client.get(url(system_analysis))).json() == {"feedback": None}
    saved = (await client.post(url(system_analysis), json={"note": "fine"})).json()
    response = await client.get(url(system_analysis))
    assert (response.status_code, response.json()) == (200, {"feedback": saved})

    sign_in(OTHER)
    response = await client.get(url(system_analysis))
    assert (response.status_code, response.json()) == (200, {"feedback": None})


async def test_delete_feedback_204_and_idempotent(
    client: httpx.AsyncClient, sign_in: SignIn, system_analysis: str
) -> None:
    for user in (OWNER, OTHER):
        sign_in(user)
        await client.post(url(system_analysis), json={"useful": True})

    for _ in range(2):
        assert (await client.delete(url(system_analysis))).status_code == 204
        # The feedback of the other user stays.
        assert [row.user_id for row in load(system_analysis)] == [OWNER]


@pytest.mark.parametrize(
    "body", [{}, {"note": "  "}, {"note": "x" * 501}, {"note": "a\x00b"}, {"useful": "maybe"}]
)
async def test_invalid_feedback_422(
    client: httpx.AsyncClient, sign_in: SignIn, owned_analysis: str, body: dict[str, Any]
) -> None:
    sign_in(OWNER)
    response = await client.post(url(owned_analysis), json=body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert load(owned_analysis) == []


async def test_deleting_an_analysis_deletes_its_feedback(
    client: httpx.AsyncClient, sign_in: SignIn, owned_analysis: str
) -> None:
    sign_in(OWNER)
    await client.post(url(owned_analysis), json={"useful": True})
    assert (await client.delete(f"/api/v1/analyses/{owned_analysis}")).status_code == 204
    assert load(owned_analysis) == []
