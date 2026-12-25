"""Tests for the bodies of the watchlist and board refresh requests."""

from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.api.v1.schemas import (
    InternalRefreshBoardRequest,
    WatchlistItemIn,
    WatchlistItemUpdate,
)
from app.core.config import Settings, get_settings
from app.services.watchlist_service import describe_movement

ITEM = {"match_id": str(uuid4()), "market": "1x2_home"}


def test_watchlist_item_defaults() -> None:
    item = WatchlistItemIn.model_validate(ITEM)
    assert (item.threshold_pct, item.alert_on_verdict) == (0.05, True)
    for threshold in (0.005, 0.5):
        WatchlistItemIn.model_validate({**ITEM, "threshold_pct": threshold})


@pytest.mark.parametrize(
    "fields",
    [
        {"market": "nope"},
        {"match_id": "nope"},
        {"threshold_pct": 0.004},
        {"threshold_pct": 0.51},
        {"threshold_pct": float("nan")},
        {"unknown": "x"},
    ],
)
def test_invalid_watchlist_items(fields: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        WatchlistItemIn.model_validate({**ITEM, **fields})


def test_watchlist_update() -> None:
    empty = WatchlistItemUpdate()
    assert empty.threshold_pct is empty.alert_on_verdict is None
    assert WatchlistItemUpdate(threshold_pct=0.1).threshold_pct == 0.1
    for fields in ({"market": "1x2_home"}, {"threshold_pct": 0.6}):
        with pytest.raises(ValidationError):
            WatchlistItemUpdate.model_validate(fields)


def test_refresh_request(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    for name in ("board_refresh_window_hours", "board_refresh_max_matches"):
        monkeypatch.setattr(settings, name, Settings.model_fields[name].default)
    assert InternalRefreshBoardRequest().model_dump() == {
        "window_hours": 24,
        "max_matches": 8,
        "force_synthetic": False,
        "skip_ingest": False,
    }
    monkeypatch.setattr(settings, "board_refresh_max_matches", 3)
    assert InternalRefreshBoardRequest().max_matches == 3
    for fields in ({"window_hours": 0}, {"window_hours": 169}, {"max_matches": 100}):
        with pytest.raises(ValidationError):
            InternalRefreshBoardRequest.model_validate(fields)


def test_movement() -> None:
    def tick(hour: int, price: str, bookmaker: str, is_opening: bool = False) -> dict[str, Any]:
        time = f"2025-03-15T{hour:02}:00:00+00:00"
        return {
            "bookmaker": bookmaker,
            "price": price,
            "timestamp_iso": time,
            "is_opening": is_opening,
        }

    ticks = [tick(8, "2.000", "A"), tick(9, "2.500", "B"), tick(10, "1.900", "A")]
    # The best current price is B's, and nothing is marked as the opening.
    assert describe_movement(ticks) == {
        "current_best_odds": "2.500",
        "opening_price": "2.000",
        "movement_pct": 25.0,
    }
    ticks[1]["is_opening"] = True
    assert describe_movement(ticks)["opening_price"] == "2.500"
    assert set(describe_movement([]).values()) == {None}
