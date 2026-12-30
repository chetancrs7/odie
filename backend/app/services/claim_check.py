"""Decide whether something the user heard is already in the price.

The steps: news that resembles the claim (found by the caller) -> timeline of the news and the
first line move -> classification -> evidence to save.

Pure functions without I/O, settings or an LLM, so the same input always gives the same result.
The only exception is `classify_claim`, which uses the current time unless it is given one.
"""

from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

NEWS_FIELDS = ("id", "title", "source", "url", "published_at_iso", "similarity")
PRECEDENT_FIELDS = ("id", "summary", "movement_type", "league", "similarity")


def _parse_iso(ts: str | None) -> datetime | None:
    """Parse a timestamp ending in Z or an offset. Without either, it is UTC."""
    if not ts or not isinstance(ts, str):
        return None
    try:
        parsed = datetime.fromisoformat(ts)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _bookmaker_moves(
    ticks: list[tuple[datetime, dict[str, Any]]], threshold: float
) -> dict[str, Any]:
    """Compare one bookmaker's ticks, oldest first, with its own opening price."""
    opened_at, opening = next((item for item in ticks if item[1].get("is_opening")), ticks[0])
    opening_price = float(opening["price"])
    first: tuple[datetime, str, float] | None = None
    largest: float | None = None
    for moment, tick in ticks:
        if moment <= opened_at:
            continue
        # Rounded, because 2.55 / 2.50 is slightly below 2% in floating point.
        pct = round((float(tick["price"]) - opening_price) / opening_price * 100, 2)
        if first is None and abs(pct) >= threshold:
            first = (moment, tick["timestamp_iso"], pct)
        if largest is None or abs(pct) > abs(largest):
            largest = pct
    return {
        "opening_price": opening_price,
        "current_price": float(ticks[-1][1]["price"]),
        "first": first,
        "largest": largest,
    }


def compute_timeline(
    odds_history: list[dict[str, Any]],
    most_relevant_news: dict[str, Any] | None,
    *,
    move_threshold_pct: float,
) -> dict[str, Any]:
    """Return the first significant line move and its distance from the news.

    Each bookmaker is compared with its own opening price. Their margins differ, so a gap
    between two of them is not a move. The first one to reach the threshold sets the time.
    `opening_price` and `current_price` are from that bookmaker, or from the one that moved
    most if none reached it.

    `gap_minutes` is positive if the line moved after the news, and negative if before.
    """
    by_bookmaker: dict[str, list[tuple[datetime, dict[str, Any]]]] = defaultdict(list)
    for tick in odds_history:
        moment = _parse_iso(tick.get("timestamp_iso"))
        if moment:
            by_bookmaker[tick.get("bookmaker") or ""].append((moment, tick))
    moves = [
        _bookmaker_moves(sorted(ticks, key=lambda item: item[0]), move_threshold_pct)
        for ticks in by_bookmaker.values()
    ]

    news_iso = (most_relevant_news or {}).get("published_at_iso")
    timeline: dict[str, Any] = {
        "opening_price": None,
        "current_price": None,
        "first_move_at_iso": None,
        "move_pct": None,
        "max_move_pct": None,
        "news_published_at_iso": news_iso,
        "gap_minutes": None,
    }
    if not moves:
        return timeline

    largest = max(moves, key=lambda move: abs(move["largest"] or 0))
    timeline["max_move_pct"] = largest["largest"]
    movers = [move for move in moves if move["first"]]
    shown = min(movers, key=lambda move: move["first"][0]) if movers else largest
    timeline["opening_price"] = shown["opening_price"]
    timeline["current_price"] = shown["current_price"]
    if shown["first"]:
        moved_at, timeline["first_move_at_iso"], timeline["move_pct"] = shown["first"]
        published_at = _parse_iso(news_iso)
        if published_at:
            gap = (moved_at - published_at).total_seconds() / 60
            timeline["gap_minutes"] = round(gap, 1)
    return timeline


def filter_relevant_news(
    news_items: list[dict[str, Any]], min_similarity: float
) -> list[dict[str, Any]]:
    """Return the items that are similar enough, the most similar first and each ID once."""
    relevant: dict[Any, dict[str, Any]] = {}
    for item in sorted(news_items, key=lambda item: item.get("similarity") or 0.0, reverse=True):
        if (item.get("similarity") or 0.0) >= min_similarity:
            relevant.setdefault(item.get("id"), item)
    return list(relevant.values())


def _result(status: str, confidence: float, reasoning: str) -> dict[str, Any]:
    return {"status": status, "reasoning": reasoning, "confidence": confidence}


def classify_claim(
    *,
    has_relevant_news: bool,
    timeline: dict[str, Any],
    partial_move_threshold_pct: float,
    timeline_window_hours: int,
    news_max_age_hours: int,
    now_iso: str | None = None,
) -> dict[str, Any]:
    """Return `status`, `reasoning` and `confidence`. The first rule that matches applies."""
    if not has_relevant_news:
        return _result(
            "no_evidence", 0.35, "No news articles match your claim with sufficient confidence."
        )

    if timeline["first_move_at_iso"] is not None:
        gap, move_pct = timeline["gap_minutes"], timeline["move_pct"]
        if gap is None or abs(gap) > timeline_window_hours * 60:
            return _result(
                "no_evidence",
                0.4,
                "A significant line move exists but is not correlated in time with this news.",
            )
        if gap >= 0:
            return _result(
                "already_priced_in",
                0.8,
                f"The line moved {move_pct:+.1f}% about {gap:.0f} min after the news was "
                "published. The market has already adjusted.",
            )
        return _result(
            "already_priced_in",
            0.75,
            f"The line moved {move_pct:+.1f}% about {abs(gap):.0f} min before this news "
            "surfaced. The market anticipated it.",
        )

    max_move_pct = timeline["max_move_pct"]
    if max_move_pct is not None and abs(max_move_pct) >= partial_move_threshold_pct:
        return _result(
            "partially_priced_in",
            0.55,
            f"The line moved {max_move_pct:+.1f}%, so the market may be reacting, but not with "
            "full conviction.",
        )

    published_at = _parse_iso(timeline["news_published_at_iso"])
    if published_at:
        now = _parse_iso(now_iso) or datetime.now(UTC)
        age_hours = (now - published_at).total_seconds() / 3600
        if age_hours <= news_max_age_hours:
            return _result(
                "not_priced_in",
                0.65,
                f"The news was published {max(age_hours, 0):.1f}h ago and the line has not moved "
                "meaningfully yet. The market may not have fully reacted.",
            )
    return _result(
        "no_evidence", 0.45, "News is stale and no meaningful line movement has occurred."
    )


def build_evidence(
    relevant_news: list[dict[str, Any]],
    precedents: list[dict[str, Any]],
    *,
    max_news: int = 3,
    max_precedents: int = 2,
) -> list[dict[str, Any]]:
    """Return the evidence to save: news first, then precedents."""
    return [
        {"kind": "news", **{name: item.get(name) for name in NEWS_FIELDS}}
        for item in relevant_news[:max_news]
    ] + [
        {"kind": "precedent", **{name: item.get(name) for name in PRECEDENT_FIELDS}}
        for item in precedents[:max_precedents]
    ]
