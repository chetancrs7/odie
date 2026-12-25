"""Tests for the timeline and the classification of a claim."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from app.services.claim_check import (
    _parse_iso,
    build_evidence,
    classify_claim,
    compute_timeline,
    filter_relevant_news,
)

NOW = "2025-03-15T12:00:00+00:00"


def at(time: str) -> str:
    return f"2025-03-15T{time}:00+00:00"


def tick(time: str, price: float, bookmaker: str = "Pinnacle", **fields: Any) -> dict[str, Any]:
    return {
        "bookmaker": bookmaker,
        "price": f"{price:.3f}",
        "timestamp_iso": at(time),
        "is_opening": False,
        **fields,
    }


def timeline_of(ticks: list[dict[str, Any]], published: str | None = None) -> dict[str, Any]:
    news = {"published_at_iso": published} if published else None
    return compute_timeline(ticks, news, move_threshold_pct=2.0)


def test_parse_iso() -> None:
    expected = datetime(2025, 3, 15, 9, tzinfo=UTC)
    for text in ("2025-03-15T09:00:00Z", at("09:00"), "2025-03-15T09:00:00"):
        assert _parse_iso(text) == expected
    assert _parse_iso("soon") is _parse_iso("") is _parse_iso(None) is None


# --- Timeline ---
def test_no_ticks() -> None:
    timeline = timeline_of([], at("09:00"))
    assert timeline.pop("news_published_at_iso") == at("09:00")
    assert set(timeline.values()) == {None}


def test_only_the_opening_tick() -> None:
    timeline = timeline_of([tick("08:00", 2.0, is_opening=True)])
    assert timeline["opening_price"] == timeline["current_price"] == 2.0
    assert timeline["first_move_at_iso"] is timeline["max_move_pct"] is None


def test_no_significant_move() -> None:
    timeline = timeline_of([tick("08:00", 2.0), tick("09:00", 2.006), tick("10:00", 2.002)])
    assert timeline["first_move_at_iso"] is timeline["move_pct"] is None
    assert timeline["max_move_pct"] == pytest.approx(0.3)


@pytest.mark.parametrize(
    ("opening", "price", "expected"),
    # 2.55 is exactly 2% above 2.50, but not in floating point.
    [(2.0, 2.06, 3.0), (2.0, 1.95, -2.5), (2.5, 2.55, 2.0)],
)
def test_significant_move(opening: float, price: float, expected: float) -> None:
    # The order of the list does not matter.
    ticks = [tick("10:00", opening * 1.2), tick("09:00", price), tick("08:00", opening)]
    timeline = timeline_of(ticks)
    assert timeline["first_move_at_iso"] == at("09:00")
    assert timeline["move_pct"] == expected
    assert timeline["max_move_pct"] == 20
    assert timeline["current_price"] == opening * 1.2


@pytest.mark.parametrize(
    ("published", "gap"),
    [(at("09:00"), 45.0), (at("10:45"), -60.0), (None, None), ("soon", None)],
)
def test_gap_between_news_and_move(published: str | None, gap: float | None) -> None:
    timeline = timeline_of([tick("08:00", 2.0), tick("09:45", 1.9)], published)
    assert timeline["gap_minutes"] == gap


def test_opening_flag_decides_the_opening_tick() -> None:
    ticks = [tick("08:00", 3.0), tick("09:00", 2.0, is_opening=True), tick("10:00", 2.01)]
    timeline = timeline_of(ticks)
    assert timeline["opening_price"] == 2.0
    assert timeline["max_move_pct"] == 0.5


def test_bookmakers_are_not_compared_with_each_other() -> None:
    flat = [
        tick("08:00", 2.0, is_opening=True),
        tick("08:30", 1.92, "Bet365"),
        tick("09:00", 2.0),
        tick("09:30", 1.92, "Bet365"),
    ]
    assert timeline_of(flat)["first_move_at_iso"] is None
    assert timeline_of(flat)["max_move_pct"] == 0

    # The first bookmaker that moves sets the time.
    moved = timeline_of([*flat, tick("11:00", 1.8), tick("10:00", 1.86, "Bet365")])
    assert moved["first_move_at_iso"] == at("10:00")
    assert moved["move_pct"] == pytest.approx(-3.12)
    assert (moved["opening_price"], moved["current_price"]) == (1.92, 1.86)
    assert moved["max_move_pct"] == -10


# --- News ---
def test_relevant_news() -> None:
    items = [
        {"id": 1, "similarity": 0.6},
        {"id": 2, "similarity": 0.4},
        {"id": 3, "similarity": 0.7},
        {"id": 1, "similarity": 0.58},
        {"id": 4},
        {"id": 5, "similarity": 0.55},
    ]
    assert filter_relevant_news(items, 0.55) == [items[2], items[0], items[5]]


# --- Classification ---
def classify(now_iso: str | None = NOW, relevant: bool = True, **fields: Any) -> dict[str, Any]:
    timeline = {**timeline_of([]), **fields}
    return classify_claim(
        has_relevant_news=relevant,
        timeline=timeline,
        partial_move_threshold_pct=0.5,
        timeline_window_hours=24,
        news_max_age_hours=48,
        now_iso=now_iso,
    )


def moved(gap_minutes: float | None) -> dict[str, Any]:
    return {"first_move_at_iso": at("09:00"), "move_pct": -2.5, "gap_minutes": gap_minutes}


@pytest.mark.parametrize(
    ("fields", "status", "confidence", "text"),
    [
        ({"relevant": False, **moved(45)}, "no_evidence", 0.35, "No news articles"),
        (moved(45), "already_priced_in", 0.8, "moved -2.5% about 45 min after"),
        (moved(-60), "already_priced_in", 0.75, "about 60 min before this news surfaced"),
        (moved(24 * 60), "already_priced_in", 0.8, "after"),
        (moved(48 * 60), "no_evidence", 0.4, "not correlated in time"),
        (moved(None), "no_evidence", 0.4, "not correlated in time"),
        ({"max_move_pct": -0.7}, "partially_priced_in", 0.55, "moved -0.7%"),
        (
            {"max_move_pct": 0.2, "news_published_at_iso": at("07:00")},
            "not_priced_in",
            0.65,
            "published 5.0h ago",
        ),
        ({"news_published_at_iso": "2025-03-12T12:00:00Z"}, "no_evidence", 0.45, "stale"),
        ({"news_published_at_iso": None}, "no_evidence", 0.45, "stale"),
    ],
    ids=[
        "no news",
        "after",
        "before",
        "edge of the window",
        "outside the window",
        "unknown gap",
        "partial move",
        "recent news",
        "old news",
        "undated news",
    ],
)
def test_classification(fields: dict[str, Any], status: str, confidence: float, text: str) -> None:
    result = classify(**fields)
    assert (result["status"], result["confidence"]) == (status, confidence)
    assert text in result["reasoning"]


def test_the_current_time_is_the_default() -> None:
    published = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    assert classify(None, news_published_at_iso=published)["status"] == "not_priced_in"


# --- Evidence ---
def test_evidence() -> None:
    news = [{"id": number, "title": "t", "body": "long"} for number in range(5)]
    precedents = [{"id": number, "summary": "s", "created_at_iso": NOW} for number in range(3)]

    evidence = build_evidence(news, precedents)

    assert [(item["kind"], item["id"]) for item in evidence] == [
        ("news", 0),
        ("news", 1),
        ("news", 2),
        ("precedent", 0),
        ("precedent", 1),
    ]
    assert set(evidence[0]) == {
        "kind",
        "id",
        "title",
        "source",
        "url",
        "published_at_iso",
        "similarity",
    }
    assert set(evidence[-1]) == {
        "kind",
        "id",
        "summary",
        "movement_type",
        "league",
        "similarity",
    }
    assert build_evidence([], []) == []
