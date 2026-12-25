"""Tests for loading the profile, without a database."""

from typing import Any

import pytest

from app.agents.nodes import load_user_context
from app.agents.state import OdyxState


def use_profile(monkeypatch: pytest.MonkeyPatch, profile: dict[str, Any] | None) -> list[str]:
    """Replace the query, and return the list of users that it is asked for."""
    asked: list[str] = []

    def fetch(user_id: str) -> dict[str, Any] | None:
        asked.append(user_id)
        return profile

    monkeypatch.setattr(load_user_context, "_fetch_profile", fetch)
    return asked


@pytest.mark.parametrize("user_id", [None, "", "guest:abc-123"])
async def test_guests_are_not_looked_up(
    monkeypatch: pytest.MonkeyPatch, user_id: str | None
) -> None:
    asked = use_profile(monkeypatch, {"risk_appetite": "aggressive"})

    result = await load_user_context.run(OdyxState(user_id=user_id))

    assert result["user_profile"] is None
    assert result["trace"][0]["summary"] == "guest"
    assert asked == []


async def test_saved_profile_is_loaded(monkeypatch: pytest.MonkeyPatch) -> None:
    profile = {"risk_appetite": "aggressive", "user_exists": True}
    asked = use_profile(monkeypatch, profile)

    result = await load_user_context.run(OdyxState(user_id="real-user"))

    assert result["user_profile"] == profile
    assert result["trace"][0]["summary"] == "profile loaded"
    assert asked == ["real-user"]


async def test_user_without_a_profile_gets_the_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    use_profile(monkeypatch, None)

    result = await load_user_context.run(OdyxState(user_id="real-user"))

    assert result["user_profile"] == {
        "user_id": "real-user",
        "risk_appetite": "balanced",
        "bankroll_band": None,
        "max_exposure_pct": 0.02,
        "books": [],
        "leagues": [],
        "depth_default": "deep",
        "user_exists": False,
    }
    assert result["trace"][0]["summary"] == "no profile (defaults)"
