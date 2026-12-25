"""Tests for requests with a bet."""

from typing import Any

import httpx
import pytest

from tests.api.conftest import FakeRunner
from tests.api.test_endpoints_db import body, parse_events

pytestmark = pytest.mark.db

URL = "/api/v1/analyze"


@pytest.mark.parametrize("url", [URL, f"{URL}/stream"], ids=["json", "stream"])
async def test_quick_mode_rejects_a_bet(
    client: httpx.AsyncClient,
    guest_headers: dict[str, str],
    seeded_match: dict[str, Any],
    fake_runner: FakeRunner,
    url: str,
) -> None:
    request = body(seeded_match, depth_mode="quick", bet_context={"user_odds": 1.90})
    response = await client.post(url, json=request, headers=guest_headers)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert "bet_context requires depth_mode='deep'" in response.text
    assert fake_runner.calls == []


@pytest.mark.parametrize(
    "bet",
    [
        {"user_odds": 1.90, "stake": 10},
        {"user_odds": 3.40, "bet_type": "multi", "legs": [{"selection": "btts_yes"}]},
    ],
    ids=["single", "multi"],
)
async def test_deep_mode_passes_the_bet_on(
    client: httpx.AsyncClient,
    guest_headers: dict[str, str],
    seeded_match: dict[str, Any],
    fake_runner: FakeRunner,
    bet: dict[str, Any],
) -> None:
    request = body(seeded_match, depth_mode="deep", bet_context=bet)
    response = await client.post(URL, json=request, headers=guest_headers)

    assert response.status_code == 200
    [(_, payload)] = fake_runner.calls
    assert payload.bet_context is not None
    assert payload.bet_context.model_dump(exclude_unset=True) == bet


async def test_stream_with_a_bet(
    client: httpx.AsyncClient,
    guest_headers: dict[str, str],
    seeded_match: dict[str, Any],
    fake_runner: FakeRunner,
) -> None:
    fake_runner.events = [("node_started", {"node": "portfolio_risk"})]
    request = body(seeded_match, bet_context={"user_odds": 1.90})
    response = await client.post(f"{URL}/stream", json=request, headers=guest_headers)

    events = parse_events(response.text)
    assert events[0] == fake_runner.events[0]
    assert events[-1][0] == "final" and events[-1][1]["analysis_id"]
