"""Tests for the calibration, reliability and settlement endpoints."""

from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import select

from app.core.auth import Principal
from app.core.config import get_settings
from app.db.models import Feedback, UserEstimate
from app.db.session import SessionLocal
from tests.api.conftest import insert_analysis

pytestmark = pytest.mark.db

CALIBRATION = "/api/v1/me/calibration"
RELIABILITY = "/api/v1/me/reliability"
SETTLE = "/api/v1/internal/settle-estimates"


@pytest.fixture
def token() -> dict[str, str]:
    return {"X-Internal-Token": get_settings().internal_api_token.get_secret_value()}


def add_analysis(match: dict[str, Any], user: Principal, market: str, right: bool) -> str:
    """Save an analysis with an open estimate and a rating. They go away with the match."""
    analysis_id = insert_analysis(match["match_id"], user.subject, market=market)
    ids = {"analysis_id": UUID(analysis_id), "user_id": user.subject}
    with SessionLocal() as session:
        session.add(UserEstimate(**ids, estimate=Decimal("0.7")))
        session.add(Feedback(**ids, useful=True, verdict_right=right))
        session.commit()
    return analysis_id


@pytest.mark.parametrize("url", [CALIBRATION, RELIABILITY])
async def test_needs_a_signed_in_user(
    client: httpx.AsyncClient, guest_headers: dict[str, str], url: str
) -> None:
    assert (await client.get(url)).status_code == 401
    assert (await client.get(url, headers=guest_headers)).status_code == 403


async def test_settled_estimate_appears_in_the_calibration(
    client: httpx.AsyncClient,
    as_user: Principal,
    seeded_match: dict[str, Any],
    token: dict[str, str],
) -> None:
    analysis_id = add_analysis(seeded_match, as_user, "1x2_home", True)
    add_analysis(seeded_match, as_user, "1x2_draw", False)
    before = (await client.get(CALIBRATION)).json()["estimates"]
    assert (before["pending"], before["settled"], before["brier_score"]) == (2, 0, None)

    body = {"settlements": [{"analysis_id": analysis_id, "actual_outcome": "home"}]}
    for updated in (1, 0):
        response = await client.post(SETTLE, json=body, headers=token)
        assert (response.status_code, response.json()) == (
            200,
            {"processed": 1, "updated": updated},
        )
    with SessionLocal() as session:
        query = select(UserEstimate.actual_outcome).filter_by(analysis_id=UUID(analysis_id))
        assert session.scalar(query) == "home"

    response = await client.get(CALIBRATION)
    assert response.status_code == 200
    result = response.json()
    assert result["user_id"] == as_user.subject
    assert result["feedback"] == {
        "total": 2,
        "useful_true": 2,
        "useful_false": 0,
        "verdict_right_true": 1,
        "verdict_right_false": 1,
    }
    estimates = result["estimates"]
    assert (estimates["pending"], estimates["settled"], estimates["brier_score"]) == (1, 1, 0.09)
    assert len(estimates["buckets"]) == 10
    assert estimates["buckets"][7] == {
        "bucket": "0.7-0.8",
        "count": 1,
        "mean_estimate": 0.7,
        "actual_win_rate": 1.0,
        "gap": 0.3,
    }


async def test_reliability(
    client: httpx.AsyncClient, as_user: Principal, seeded_match: dict[str, Any]
) -> None:
    add_analysis(seeded_match, as_user, "ou25_over", False)
    add_analysis(seeded_match, as_user, "1x2_home", True)

    response = await client.get(RELIABILITY)
    assert (response.status_code, response.json()) == (
        200,
        {
            "group_by": "league",
            "groups": [
                {
                    "key": "EPL",
                    "total": 2,
                    "verdict_right_true": 1,
                    "verdict_right_false": 1,
                    "accuracy": 0.5,
                }
            ],
        },
    )

    result = (await client.get(RELIABILITY, params={"group_by": "market"})).json()
    assert result["group_by"] == "market"
    groups = [(group["key"], group["accuracy"]) for group in result["groups"]]
    assert groups == [("1x2_home", 1.0), ("ou25_over", 0.0)]


async def test_reliability_invalid_group_422(client: httpx.AsyncClient, as_user: Principal) -> None:
    response = await client.get(RELIABILITY, params={"group_by": "team"})
    assert response.status_code == 422


async def test_settling_needs_the_internal_token(
    client: httpx.AsyncClient, guest_headers: dict[str, str]
) -> None:
    for headers in ({}, guest_headers, {"X-Internal-Token": "wrong"}):
        response = await client.post(SETTLE, json={"settlements": []}, headers=headers)
        assert response.status_code == 401


async def test_invalid_settlements_422(client: httpx.AsyncClient, token: dict[str, str]) -> None:
    item = {"analysis_id": str(uuid4()), "actual_outcome": "home"}
    for settlements in ([{**item, "actual_outcome": "win"}], [item] * 201):
        response = await client.post(SETTLE, json={"settlements": settlements}, headers=token)
        assert response.status_code == 422
