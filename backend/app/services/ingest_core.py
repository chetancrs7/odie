"""Odds ingestion logic shared by the Lambda and the app.

Lambda-safe: this file is zipped next to handler.py, so it may import only the standard
library and boto3 (which the Lambda runtime provides).
"""

import hashlib
import json
import math
import os
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import NAMESPACE_URL, uuid5

import boto3

DEFAULT_SPORT_KEYS = (
    "soccer_epl,soccer_spain_la_liga,soccer_italy_serie_a,"
    "soccer_germany_bundesliga,soccer_france_ligue_one"
)
PLACEHOLDER_KEYS = {"", "PLACEHOLDER_SET_ME", "replace_me"}

LEAGUES = {
    "soccer_epl": "EPL",
    "soccer_spain_la_liga": "La Liga",
    "soccer_italy_serie_a": "Serie A",
    "soccer_germany_bundesliga": "Bundesliga",
    "soccer_france_ligue_one": "Ligue 1",
}
TOTALS_POINT = 2.5
# The price column is NUMERIC(6, 3).
MAX_PRICE = 999.999

CLOSING_WINDOW = timedelta(minutes=5)
HISTORY_PAGE_SIZE = 20

SYNTHETIC_TEAMS = {
    "soccer_epl": ["Arsenal", "Chelsea", "Liverpool", "Manchester City", "Tottenham"],
    "soccer_spain_la_liga": ["Real Madrid", "Barcelona", "Atletico Madrid", "Sevilla"],
    "soccer_italy_serie_a": ["Juventus", "Inter", "AC Milan", "Napoli"],
    "soccer_germany_bundesliga": ["Bayern Munich", "Borussia Dortmund", "RB Leipzig", "Stuttgart"],
    "soccer_france_ligue_one": ["PSG", "Marseille", "Lyon", "Monaco"],
}
GENERIC_TEAMS = ["Rovers", "United", "City", "Athletic"]
SYNTHETIC_BOOKMAKERS = (("pinnacle", "Pinnacle"), ("bet365", "Bet365"))


class IngestError(Exception):
    """Raised when odds cannot be fetched. Messages never contain the API key."""


def _warn(message: str) -> None:
    print(f"WARNING: {message}", file=sys.stderr)


def parse_ts(ts: str) -> datetime:
    """Parse an ISO 8601 timestamp, treating one without an offset as UTC."""
    parsed = datetime.fromisoformat(ts)
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def normalize_ts(ts: str) -> str:
    """Convert any ISO 8601 timestamp to `YYYY-MM-DDTHH:MM:SSZ`."""
    return parse_ts(ts).strftime("%Y-%m-%dT%H:%M:%SZ")


def match_id_for(event_id: str) -> str:
    """Return the match ID used in both DynamoDB and Postgres."""
    return str(uuid5(NAMESPACE_URL, f"odds_api:{event_id}"))


# --- API key ---


def _usable_key(value: object) -> str | None:
    """Return a stripped key, or None for an empty or placeholder value."""
    key = value.strip() if isinstance(value, str) else ""
    return None if key in PLACEHOLDER_KEYS else key


def _get_ssm_parameter(name: str, region: str, endpoint_url: str | None) -> str | None:
    client = boto3.client("ssm", region_name=region, endpoint_url=endpoint_url)
    try:
        response = client.get_parameter(Name=name, WithDecryption=True)
    except client.exceptions.ParameterNotFound:
        return None
    except Exception:
        # LocalStack can fail to decrypt a SecureString.
        response = client.get_parameter(Name=name, WithDecryption=False)
    value: str = response["Parameter"]["Value"]
    return value


def resolve_api_key(
    event: Mapping[str, Any],
    ssm_param_name: str,
    region: str,
    endpoint_url: str | None,
    ssm_getter: Callable[[str], str | None] | None = None,
    env: Mapping[str, str] | None = None,
) -> str | None:
    """Look for a real key in the event, then ODDS_API_KEY, then SSM. Never raises."""
    env = os.environ if env is None else env
    key = _usable_key(event.get("api_key")) or _usable_key(env.get("ODDS_API_KEY"))
    if key:
        return key
    try:
        if ssm_getter is not None:
            return _usable_key(ssm_getter(ssm_param_name))
        return _usable_key(_get_ssm_parameter(ssm_param_name, region, endpoint_url))
    except Exception as error:
        _warn(f"could not read the API key from SSM ({type(error).__name__})")
        return None


# --- Events: live or synthetic ---


def call_odds_api(
    base_url: str,
    api_key: str,
    sport_keys: list[str],
    regions: str,
    markets: str,
    timeout: int = 15,
) -> list[dict[str, Any]]:
    """Fetch the odds of every sport key, raising IngestError if any request fails."""
    events: list[dict[str, Any]] = []
    query = urllib.parse.urlencode(
        {"apiKey": api_key, "regions": regions, "markets": markets, "oddsFormat": "decimal"}
    )
    for sport_key in sport_keys:
        url = f"{base_url}/sports/{urllib.parse.quote(sport_key)}/odds/?{query}"
        request = urllib.request.Request(url, headers={"Accept": "application/json"})
        # `from None` throughout: the original errors can carry the URL and so the key.
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = json.loads(response.read())
        except urllib.error.HTTPError as error:
            raise IngestError(f"Odds API returned HTTP {error.code} for {sport_key}") from None
        except OSError as error:  # includes URLError and timeouts
            raise IngestError(
                f"Odds API request failed for {sport_key} ({type(error).__name__})"
            ) from None
        except ValueError:
            raise IngestError(f"Odds API returned invalid JSON for {sport_key}") from None
        if not isinstance(payload, list):
            raise IngestError(f"Odds API returned an unexpected payload for {sport_key}")
        events.extend(payload)
    return events


def generate_synthetic_events(
    now_iso: str, sport_keys: list[str], match_count: int = 3
) -> list[dict[str, Any]]:
    """Return events shaped like The Odds API's, identical for identical input.

    Match IDs and prices depend only on the date, so later runs on the same day find
    unchanged prices, as they would for a quiet market.
    """
    now = parse_ts(now_iso)
    timestamp = normalize_ts(now_iso)
    date_str = now.strftime("%Y-%m-%d")
    events = []
    for index in range(match_count if sport_keys else 0):
        sport_key = sport_keys[index % len(sport_keys)]
        event_id = f"synthetic-{date_str}-{index}"
        digest = hashlib.sha256(f"{match_id_for(event_id)}:{date_str}".encode()).hexdigest()
        rng = random.Random(int(digest[:8], 16))

        home, away = rng.sample(SYNTHETIC_TEAMS.get(sport_key, GENERIC_TEAMS), 2)
        kickoff = now + timedelta(minutes=rng.randint(2 * 60, 48 * 60))
        bookmakers = []
        for key, title in SYNTHETIC_BOOKMAKERS:
            h2h = [
                {"name": name, "price": round(rng.uniform(1.30, 4.50), 2)}
                for name in (home, "Draw", away)
            ]
            totals = [
                {"name": name, "price": round(rng.uniform(1.60, 2.40), 2), "point": TOTALS_POINT}
                for name in ("Over", "Under")
            ]
            bookmakers.append(
                {
                    "key": key,
                    "title": title,
                    "last_update": timestamp,
                    "markets": [
                        {"key": "h2h", "outcomes": h2h},
                        {"key": "totals", "outcomes": totals},
                    ],
                }
            )
        events.append(
            {
                "id": event_id,
                "sport_key": sport_key,
                "sport_title": LEAGUES.get(sport_key, sport_key),
                "commence_time": kickoff.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "home_team": home,
                "away_team": away,
                "bookmakers": bookmakers,
            }
        )
    return events


def fetch_events(
    *,
    api_key: str | None,
    force_synthetic: bool,
    use_fallback: bool,
    now_iso: str,
    base_url: str,
    sport_keys: list[str],
    regions: str,
    markets: str,
    synthetic_match_count: int,
) -> tuple[str, list[dict[str, Any]], list[str]]:
    """Return (mode, events, errors), using synthetic events when live odds are unavailable."""
    errors: list[str] = []
    if not force_synthetic:
        if api_key:
            try:
                return "live", call_odds_api(base_url, api_key, sport_keys, regions, markets), []
            except IngestError as error:
                errors.append(str(error))
        elif not use_fallback:
            errors.append("No Odds API key is configured")
        if not use_fallback:
            return "live", [], errors
    events = generate_synthetic_events(now_iso, sport_keys, synthetic_match_count)
    return "synthetic", events, errors


# --- Transform ---


def _market_name(
    market_key: str, outcome: Mapping[str, Any], home_team: str, away_team: str
) -> str | None:
    """Map an outcome to Odie's market name, or None if Odie does not track it."""
    name = outcome["name"]
    if market_key == "h2h":
        return {home_team: "1x2_home", "Draw": "1x2_draw", away_team: "1x2_away"}.get(name)
    if market_key == "totals" and outcome.get("point") == TOTALS_POINT:
        return {"Over": "ou25_over", "Under": "ou25_under"}.get(name)
    if market_key == "btts":
        return {"Yes": "btts_yes", "No": "btts_no"}.get(name)
    return None


def _format_price(value: Any) -> str:
    price = float(value)
    if not (math.isfinite(price) and 1 <= price <= MAX_PRICE):
        raise ValueError("price out of range")
    return f"{price:.3f}"


def transform_events_to_ticks(
    events: list[dict[str, Any]], now_iso: str, ttl_days: int = 30
) -> list[dict[str, Any]]:
    """Flatten API events into DynamoDB items, skipping malformed parts with a warning.

    `is_opening` and `is_closing` are added by the writer, which knows the price history.
    """
    now = parse_ts(now_iso)
    ingested_at = normalize_ts(now_iso)
    expires_at = int((now + timedelta(days=ttl_days)).timestamp())
    ticks: list[dict[str, Any]] = []

    for event in events:
        try:
            event_id = event["id"]
            home_team, away_team = event["home_team"], event["away_team"]
            common = {
                "match_id": match_id_for(event_id),
                "external_id": f"odds_api:{event_id}",
                "sport_key": event["sport_key"],
                "league": LEAGUES.get(event["sport_key"], event["sport_key"]),
                "home_team": home_team,
                "away_team": away_team,
                "kickoff_iso": normalize_ts(event["commence_time"]),
                "ingested_at": ingested_at,
                "expires_at": expires_at,
            }
            bookmakers = list(event["bookmakers"])
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            _warn(f"skipped a malformed event ({type(error).__name__})")
            continue

        for bookmaker in bookmakers:
            try:
                bookmaker_key, title = bookmaker["key"], bookmaker["title"]
                markets = list(bookmaker["markets"])
            except (KeyError, TypeError) as error:
                _warn(f"skipped a malformed bookmaker in {event_id} ({type(error).__name__})")
                continue
            for market in markets:
                try:
                    # The API is phasing out the bookmaker-level field for this one.
                    updated = bookmaker.get("last_update") or market["last_update"]
                    timestamp = normalize_ts(updated)
                    market_ticks = []
                    for outcome in market["outcomes"]:
                        name = _market_name(market["key"], outcome, home_team, away_team)
                        if name is None:
                            continue
                        market_ticks.append(
                            {
                                **common,
                                "tick_key": f"{timestamp}#{name}#{bookmaker_key}",
                                "market": name,
                                "bookmaker": title,
                                "bookmaker_key": bookmaker_key,
                                "price": _format_price(outcome["price"]),
                                "timestamp_iso": timestamp,
                            }
                        )
                except (KeyError, TypeError, ValueError, AttributeError) as error:
                    _warn(f"skipped a malformed market in {event_id} ({type(error).__name__})")
                    continue
                ticks.extend(market_ticks)
    return ticks


def is_closing_tick(kickoff: datetime, now: datetime) -> bool:
    """Return whether a price seen now counts as a closing price."""
    return kickoff - now <= CLOSING_WINDOW


# --- DynamoDB ---


class _PriceHistory:
    """Latest stored price per market and bookmaker of one match, read newest first.

    A match can have more ticks than one page holds, so older pages are read until the
    wanted market and bookmaker turns up or the history ends.
    """

    def __init__(self, table: Any, match_id: str) -> None:
        self._table = table
        self._query: dict[str, Any] | None = {
            "KeyConditionExpression": "match_id = :m",
            "ExpressionAttributeValues": {":m": match_id},
            "ScanIndexForward": False,
            "Limit": HISTORY_PAGE_SIZE,
        }
        self._latest: dict[tuple[str, str], str] = {}

    def latest(self, key: tuple[str, str]) -> str | None:
        while key not in self._latest and self._query is not None:
            page = self._table.query(**self._query)
            for item in page["Items"]:
                self._latest.setdefault((item["market"], item["bookmaker_key"]), item["price"])
            if "LastEvaluatedKey" in page:
                self._query["ExclusiveStartKey"] = page["LastEvaluatedKey"]
            else:
                self._query = None
        return self._latest.get(key)

    def record(self, key: tuple[str, str], price: str) -> None:
        self._latest[key] = price


def write_ticks_to_dynamodb(
    table_name: str,
    items: list[dict[str, Any]],
    region: str,
    endpoint_url: str | None,
    kickoff_by_match: dict[str, str],
    now_iso: str,
) -> dict[str, int]:
    """Store the ticks whose price differs from the latest one for that bookmaker."""
    table = boto3.resource("dynamodb", region_name=region, endpoint_url=endpoint_url).Table(
        table_name
    )
    now = parse_ts(now_iso)
    counts = {"written": 0, "skipped": 0, "opening": 0, "closing": 0}
    histories: dict[str, _PriceHistory] = {}
    # Batches of 25: a full live run has thousands of ticks and a 30-second limit.
    with table.batch_writer(overwrite_by_pkeys=["match_id", "tick_key"]) as batch:
        for item in items:
            match_id = item["match_id"]
            history = histories.setdefault(match_id, _PriceHistory(table, match_id))
            key = (item["market"], item["bookmaker_key"])
            latest = history.latest(key)
            if latest is not None and Decimal(latest) == Decimal(item["price"]):
                counts["skipped"] += 1
                continue
            is_opening = latest is None
            is_closing = is_closing_tick(parse_ts(kickoff_by_match[match_id]), now)
            batch.put_item(Item={**item, "is_opening": is_opening, "is_closing": is_closing})
            history.record(key, item["price"])
            counts["written"] += 1
            counts["opening"] += is_opening
            counts["closing"] += is_closing
    return counts


# --- Orchestration ---


def split_csv(value: str) -> list[str]:
    """Split a comma-separated setting, dropping blanks."""
    return [part.strip() for part in value.split(",") if part.strip()]


def utc_now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_ingest(
    event: dict[str, Any], context: object | None = None, env: Mapping[str, str] | None = None
) -> dict[str, Any]:
    """Fetch, transform and store odds in DynamoDB. Reports failures instead of raising."""
    started = time.perf_counter()
    env = os.environ if env is None else env
    summary: dict[str, Any] = {
        "mode": "synthetic" if event.get("force_synthetic") else "live",
        "events": 0,
        "ticks_generated": 0,
        "written": 0,
        "skipped": 0,
        "opening": 0,
        "closing": 0,
        "duration_ms": 0,
        "errors": [],
    }
    try:
        now_iso = normalize_ts(event.get("now_iso") or utc_now_iso())
        force_synthetic = bool(event.get("force_synthetic"))
        region = env.get("AWS_DEFAULT_REGION") or "us-east-1"
        endpoint_url = env.get("AWS_ENDPOINT_URL") or None
        ssm_param_name = env.get("ODDS_SSM_PARAM_NAME", "/odie/local/odds_api_key")
        api_key = (
            None
            if force_synthetic
            else resolve_api_key(event, ssm_param_name, region, endpoint_url, env=env)
        )
        mode, events, errors = fetch_events(
            api_key=api_key,
            force_synthetic=force_synthetic,
            use_fallback=env.get("ODDS_USE_SYNTHETIC_FALLBACK", "true").lower() == "true",
            now_iso=now_iso,
            base_url=env.get("ODDS_API_BASE_URL", "https://api.the-odds-api.com/v4"),
            sport_keys=split_csv(env.get("ODDS_SPORT_KEYS", DEFAULT_SPORT_KEYS)),
            regions=env.get("ODDS_REGIONS", "eu"),
            markets=env.get("ODDS_MARKETS", "h2h,totals"),
            synthetic_match_count=int(env.get("ODDS_SYNTHETIC_MATCH_COUNT", "3")),
        )
        summary.update(mode=mode, events=len(events), errors=errors)
        ticks = transform_events_to_ticks(events, now_iso, int(env.get("ODDS_TTL_DAYS", "30")))
        summary["ticks_generated"] = len(ticks)
        summary.update(
            write_ticks_to_dynamodb(
                env.get("ODDS_TABLE_NAME", "odie-odds-ticks"),
                ticks,
                region,
                endpoint_url,
                {tick["match_id"]: tick["kickoff_iso"] for tick in ticks},
                now_iso,
            )
        )
    except Exception as error:
        # Only the type: the message could contain request details.
        summary["errors"].append(f"Ingestion failed ({type(error).__name__})")
    summary["duration_ms"] = round((time.perf_counter() - started) * 1000)
    return summary
