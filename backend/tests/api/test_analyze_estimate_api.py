"""Tests for requests with the user's own estimate."""

from typing import Any

import httpx
import pytest

from tests.api.conftest import FakeRunner
from tests.api.test_endpoints_db import body

pytestmark = pytest.mark.db

URL = "/api/v1/analyze"


async def test_deep_analysis_passes_the_estimate_on(
    client: httpx.AsyncClient,
    guest_headers: dict[str, str],
    seeded_match: dict[str, Any],
    fake_runner: FakeRunner,
) -> None:
    request = body(seeded_match, depth_mode="deep", user_estimate=0.65)
    response = await client.post(URL, json=request, headers=guest_headers)

    assert response.status_code == 200
    [(_, payload)] = fake_runner.calls
    assert payload.user_estimate == 0.65


@pytest.mark.parametrize("url", [URL, f"{URL}/stream"], ids=["json", "stream"])
@pytest.mark.parametrize(
    ("fields", "message"),
    [
        (
            {"depth_mode": "quick", "user_estimate": 0.65},
            "user_estimate requires depth_mode='deep'",
        ),
        ({"depth_mode": "deep", "user_estimate": 0.0}, "greater than 0"),
        ({"depth_mode": "deep", "user_estimate": 1.0}, "less than 1"),
    ],
    ids=["quick", "0", "1"],
)
async def test_invalid_estimates_422(
    client: httpx.AsyncClient,
    guest_headers: dict[str, str],
    seeded_match: dict[str, Any],
    fake_runner: FakeRunner,
    url: str,
    fields: dict[str, Any],
    message: str,
) -> None:
    response = await client.post(url, json=body(seeded_match, **fields), headers=guest_headers)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert message in response.text
    assert fake_runner.calls == []
