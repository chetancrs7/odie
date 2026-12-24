"""Tests for fetching, transforming and generating odds. No network or AWS needed."""

import copy
import json
import urllib.request
from email.message import Message
from typing import Any
from urllib.error import HTTPError

import pytest

from app.services import ingest_core

NOW = "2025-03-15T10:00:00Z"
SPORT_KEYS = ingest_core.split_csv(ingest_core.DEFAULT_SPORT_KEYS)

ODDS_API_FIXTURE: list[dict[str, Any]] = [
    {
        "id": "abc123",
        "sport_key": "soccer_epl",
        "sport_title": "Premier League",
        "commence_time": "2025-03-15T15:00:00Z",
        "home_team": "Arsenal",
        "away_team": "Chelsea",
        "bookmakers": [
            {
                "key": "pinnacle",
                "title": "Pinnacle",
                "last_update": "2025-03-15T09:12:33Z",
                "markets": [
                    {
                        "key": "h2h",
                        "outcomes": [
                            {"name": "Arsenal", "price": 1.90},
                            {"name": "Draw", "price": 3.60},
                            {"name": "Chelsea", "price": 4.20},
                        ],
                    },
                    {
                        "key": "totals",
                        "outcomes": [
                            {"name": "Over", "price": 1.85, "point": 2.5},
                            {"name": "Under", "price": 1.95, "point": 2.5},
                        ],
                    },
                    {
                        "key": "btts",
                        "outcomes": [
                            {"name": "Yes", "price": 1.72},
                            {"name": "No", "price": 2.10},
                        ],
                    },
                ],
            },
            {
                "key": "bet365",
                "title": "Bet365",
                "last_update": "2025-03-15T09:10:05Z",
                "markets": [
                    {
                        "key": "h2h",
                        "outcomes": [
                            {"name": "Arsenal", "price": 1.85},
                            {"name": "Draw", "price": 3.50},
                            {"name": "Chelsea", "price": 4.00},
                        ],
                    },
                    {
                        "key": "totals",
                        "outcomes": [
                            {"name": "Over", "price": 1.80, "point": 2.5},
                            {"name": "Under", "price": 1.90, "point": 2.5},
                        ],
                    },
                    {
                        "key": "btts",
                        "outcomes": [
                            {"name": "Yes", "price": 1.70},
                            {"name": "No", "price": 2.05},
                        ],
                    },
                ],
            },
        ],
    }
]


@pytest.fixture
def events() -> list[dict[str, Any]]:
    return copy.deepcopy(ODDS_API_FIXTURE)


def prices(ticks: list[dict[str, Any]], bookmaker_key: str, prefix: str) -> dict[str, str]:
    return {
        tick["market"]: tick["price"]
        for tick in ticks
        if tick["bookmaker_key"] == bookmaker_key and tick["market"].startswith(prefix)
    }


def test_transform_h2h_mapping(events: list[dict[str, Any]]) -> None:
    ticks = ingest_core.transform_events_to_ticks(events, NOW)

    assert prices(ticks, "pinnacle", "1x2") == {
        "1x2_home": "1.900",
        "1x2_draw": "3.600",
        "1x2_away": "4.200",
    }
    assert prices(ticks, "bet365", "1x2") == {
        "1x2_home": "1.850",
        "1x2_draw": "3.500",
        "1x2_away": "4.000",
    }


def test_transform_common_fields(events: list[dict[str, Any]]) -> None:
    tick = ingest_core.transform_events_to_ticks(events, NOW, ttl_days=30)[0]

    assert tick["league"] == "EPL"
    assert (tick["home_team"], tick["away_team"]) == ("Arsenal", "Chelsea")
    assert tick["external_id"] == "odds_api:abc123"
    assert tick["bookmaker"] == "Pinnacle"
    assert tick["kickoff_iso"] == "2025-03-15T15:00:00Z"
    assert tick["timestamp_iso"] == "2025-03-15T09:12:33Z"
    assert tick["ingested_at"] == NOW
    assert tick["expires_at"] == 1744624800  # 2025-04-14T10:00:00Z


def test_transform_totals_only_point_2_5(events: list[dict[str, Any]]) -> None:
    totals = events[0]["bookmakers"][0]["markets"][1]
    totals["outcomes"].append({"name": "Over", "price": 3.10, "point": 3.5})

    ticks = ingest_core.transform_events_to_ticks(events, NOW)

    assert prices(ticks, "pinnacle", "ou25") == {"ou25_over": "1.850", "ou25_under": "1.950"}
    assert "3.100" not in {tick["price"] for tick in ticks}


def test_transform_btts_mapping(events: list[dict[str, Any]]) -> None:
    ticks = ingest_core.transform_events_to_ticks(events, NOW)

    assert prices(ticks, "pinnacle", "btts") == {"btts_yes": "1.720", "btts_no": "2.100"}
    assert prices(ticks, "bet365", "btts") == {"btts_yes": "1.700", "btts_no": "2.050"}


def test_transform_skips_malformed_parts(events: list[dict[str, Any]]) -> None:
    events[0]["bookmakers"][0]["markets"][0]["outcomes"][0]["price"] = "not a number"
    events[0]["bookmakers"][1]["markets"][0]["outcomes"][0]["price"] = float("nan")
    events.append({"id": "no-teams"})

    ticks = ingest_core.transform_events_to_ticks(events, NOW)

    assert {tick["match_id"] for tick in ticks} == {ingest_core.match_id_for("abc123")}
    assert not prices(ticks, "pinnacle", "1x2")
    assert not prices(ticks, "bet365", "1x2")
    assert len(ticks) == 8


def test_transform_uses_market_last_update(events: list[dict[str, Any]]) -> None:
    """The API documents the bookmaker-level field as deprecated."""
    bookmaker = events[0]["bookmakers"][0]
    del bookmaker["last_update"]
    for market in bookmaker["markets"]:
        market["last_update"] = "2025-03-15T09:15:00Z"

    ticks = ingest_core.transform_events_to_ticks(events, NOW)

    assert {t["timestamp_iso"] for t in ticks if t["bookmaker_key"] == "pinnacle"} == {
        "2025-03-15T09:15:00Z"
    }


def test_match_id_is_deterministic_uuid5(events: list[dict[str, Any]]) -> None:
    other = {**copy.deepcopy(events[0]), "id": "xyz789"}

    first = ingest_core.transform_events_to_ticks(events, NOW)[0]["match_id"]
    again = ingest_core.transform_events_to_ticks(events, NOW)[0]["match_id"]
    different = ingest_core.transform_events_to_ticks([other], NOW)[0]["match_id"]

    # uuid5(NAMESPACE_URL, "odds_api:abc123")
    assert first == again == ingest_core.match_id_for("abc123")
    assert first[14] == "5"
    assert different != first


def test_tick_key_format(events: list[dict[str, Any]]) -> None:
    ticks = ingest_core.transform_events_to_ticks(events, NOW)

    assert ticks[0]["tick_key"] == "2025-03-15T09:12:33Z#1x2_home#pinnacle"
    for tick in ticks:
        assert tick["tick_key"] == (
            f"{tick['timestamp_iso']}#{tick['market']}#{tick['bookmaker_key']}"
        )


@pytest.mark.parametrize(
    "raw",
    [
        "2025-03-15T09:12:33Z",
        "2025-03-15T09:12:33.123Z",
        "2025-03-15T09:12:33+00:00",
        "2025-03-15T11:12:33+02:00",
    ],
)
def test_normalize_ts(raw: str) -> None:
    assert ingest_core.normalize_ts(raw) == "2025-03-15T09:12:33Z"


def test_synthetic_is_deterministic() -> None:
    first = ingest_core.generate_synthetic_events(NOW, SPORT_KEYS, 3)
    second = ingest_core.generate_synthetic_events(NOW, SPORT_KEYS, 3)
    next_day = ingest_core.generate_synthetic_events("2025-03-16T10:00:00Z", SPORT_KEYS, 3)

    assert len(first) == 3
    assert json.dumps(first) == json.dumps(second)
    assert json.dumps(first) != json.dumps(next_day)


def test_synthetic_prices_are_stable_within_a_day() -> None:
    """Otherwise a second run on the same day would write every tick again."""

    def run(now_iso: str) -> list[tuple[str, str, str, str]]:
        events = ingest_core.generate_synthetic_events(now_iso, SPORT_KEYS, 3)
        return [
            (tick["match_id"], tick["market"], tick["bookmaker_key"], tick["price"])
            for tick in ingest_core.transform_events_to_ticks(events, now_iso)
        ]

    assert run("2025-03-15T10:00:00Z") == run("2025-03-15T18:30:00Z")


def test_synthetic_prices_in_range() -> None:
    events = ingest_core.generate_synthetic_events(NOW, SPORT_KEYS, 50)
    ticks = ingest_core.transform_events_to_ticks(events, NOW)

    assert len(ticks) == 50 * 2 * 5
    for tick in ticks:
        low, high = (1.30, 4.50) if tick["market"].startswith("1x2") else (1.60, 2.40)
        assert low <= float(tick["price"]) <= high


@pytest.mark.parametrize("placeholder", ["", "PLACEHOLDER_SET_ME", "replace_me"])
def test_resolve_api_key_placeholder_is_none(
    placeholder: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ODDS_API_KEY", placeholder)

    def resolve(ssm_value: str | None) -> str | None:
        return ingest_core.resolve_api_key({}, "/p", "us-east-1", None, lambda _: ssm_value)

    assert resolve(None) is None
    assert resolve(placeholder) is None
    assert resolve("ssm-key") == "ssm-key"


def test_resolve_api_key_order(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken_ssm(name: str) -> str | None:
        raise RuntimeError("SSM is down")

    monkeypatch.setenv("ODDS_API_KEY", "env-key")
    args = ("/p", "us-east-1", None, broken_ssm)
    assert ingest_core.resolve_api_key({"api_key": "event-key"}, *args) == "event-key"
    assert ingest_core.resolve_api_key({}, *args) == "env-key"

    monkeypatch.delenv("ODDS_API_KEY")
    assert ingest_core.resolve_api_key({}, *args) is None


def fail_with_http_401(request: urllib.request.Request, timeout: int) -> Any:
    raise HTTPError(request.full_url, 401, "Unauthorized", Message(), None)


def test_call_odds_api_http_error_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(urllib.request, "urlopen", fail_with_http_401)

    with pytest.raises(ingest_core.IngestError) as caught:
        ingest_core.call_odds_api("https://api.test/v4", "s3cret", ["soccer_epl"], "eu", "h2h")

    assert "401" in str(caught.value)
    assert "s3cret" not in str(caught.value)
    # The HTTPError holds the URL, so it must not show up in a traceback either.
    assert caught.value.__suppress_context__


def test_call_odds_api_combines_sports(
    events: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    urls: list[str] = []

    class Response:
        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *args: object) -> None:
            pass

        def read(self) -> bytes:
            return json.dumps(events).encode()

    def respond(request: urllib.request.Request, timeout: int) -> Response:
        urls.append(request.full_url)
        return Response()

    monkeypatch.setattr(urllib.request, "urlopen", respond)
    result = ingest_core.call_odds_api("https://api.test/v4", "k", SPORT_KEYS[:2], "eu", "h2h")

    assert len(result) == 2
    assert urls[0] == (
        "https://api.test/v4/sports/soccer_epl/odds/"
        "?apiKey=k&regions=eu&markets=h2h&oddsFormat=decimal"
    )
    assert "/sports/soccer_spain_la_liga/" in urls[1]


@pytest.mark.parametrize(
    ("fallback", "mode", "count"), [(True, "synthetic", 3), (False, "live", 0)]
)
def test_fetch_events_after_api_failure(
    fallback: bool, mode: str, count: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(urllib.request, "urlopen", fail_with_http_401)

    result_mode, events, errors = ingest_core.fetch_events(
        api_key="s3cret",
        force_synthetic=False,
        use_fallback=fallback,
        now_iso=NOW,
        base_url="https://api.test/v4",
        sport_keys=SPORT_KEYS,
        regions="eu",
        markets="h2h",
        synthetic_match_count=3,
    )

    assert (result_mode, len(events)) == (mode, count)
    assert errors == ["Odds API returned HTTP 401 for soccer_epl"]


class FakeTable:
    """Serves one match's stored ticks, newest first, `Limit` items at a time."""

    def __init__(self, items: list[dict[str, Any]]) -> None:
        self.items = items
        self.queries = 0

    def query(self, **request: Any) -> dict[str, Any]:
        self.queries += 1
        start = request.get("ExclusiveStartKey", 0)
        end = start + request["Limit"]
        page = {"Items": self.items[start:end]}
        return {**page, "LastEvaluatedKey": end} if end < len(self.items) else page


def test_price_history_reads_past_the_first_page() -> None:
    """Live matches have over 100 ticks per run, so 20 items are not enough."""
    stored = [
        {"market": "1x2_home", "bookmaker_key": f"book{index}", "price": f"{index}.000"}
        for index in range(50)
    ]
    # An older price of book0, which must not replace its newest one.
    stored.append({"market": "1x2_home", "bookmaker_key": "book0", "price": "9.999"})
    table = FakeTable(stored)
    history = ingest_core._PriceHistory(table, "match")

    assert history.latest(("1x2_home", "book0")) == "0.000"
    assert table.queries == 1
    assert history.latest(("1x2_home", "book45")) == "45.000"
    assert history.latest(("1x2_home", "unknown")) is None
    assert table.queries == 3
    assert history.latest(("1x2_home", "book0")) == "0.000"


def test_is_closing_tick() -> None:
    now = ingest_core.parse_ts(NOW)

    assert ingest_core.is_closing_tick(ingest_core.parse_ts("2025-03-15T10:05:00Z"), now)
    assert not ingest_core.is_closing_tick(ingest_core.parse_ts("2025-03-15T10:05:01Z"), now)


def test_run_ingest_reports_failures_instead_of_raising() -> None:
    summary = ingest_core.run_ingest({"force_synthetic": True, "now_iso": "yesterday"}, env={})

    assert summary["written"] == 0
    assert summary["errors"] == ["Ingestion failed (ValueError)"]
