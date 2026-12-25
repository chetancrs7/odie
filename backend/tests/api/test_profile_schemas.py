"""Tests for the validation of profiles."""

from typing import Any

import pytest
from pydantic import ValidationError

from app.api.v1.schemas import UserProfileIn, UserProfileOut
from app.services.profile_service import profile_to_dict


def test_every_field_has_a_default() -> None:
    assert UserProfileIn().model_dump() == {
        "risk_appetite": "balanced",
        "bankroll_band": None,
        "max_exposure_pct": 0.02,
        "books": [],
        "leagues": [],
        "depth_default": "deep",
    }


@pytest.mark.parametrize(
    "fields",
    [
        {"max_exposure_pct": 0.005},
        {"max_exposure_pct": 0.10},
        {"books": ["a" * 64] * 10, "leagues": ["EPL"] * 10},
        {"risk_appetite": "aggressive", "bankroll_band": "large", "depth_default": "quick"},
    ],
    ids=lambda fields: str(fields)[:40],
)
def test_valid_values(fields: dict[str, Any]) -> None:
    assert UserProfileIn.model_validate(fields)


@pytest.mark.parametrize(
    "fields",
    [
        {"risk_appetite": "reckless"},
        {"risk_appetite": None},
        {"bankroll_band": "huge"},
        {"max_exposure_pct": 0.001},
        {"max_exposure_pct": 0.20},
        {"books": ["a"] * 11},
        {"books": ["a" * 65]},
        {"leagues": ["a"] * 11},
        {"leagues": ["a" * 65]},
        {"depth_default": "medium"},
    ],
    ids=lambda fields: str(fields)[:40],
)
def test_invalid_values(fields: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        UserProfileIn.model_validate(fields)


def test_defaults_without_a_row() -> None:
    first = profile_to_dict(None, "u1")
    profile = UserProfileOut.model_validate(first)

    assert profile.user_id == "u1"
    assert profile.risk_appetite == "balanced"
    assert profile.created_at_iso is None and profile.updated_at_iso is None
    # The lists are not shared between callers.
    first["books"].append("x")
    assert profile_to_dict(None, "u1")["books"] == []
