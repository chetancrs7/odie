"""Refresh the board of a running API: fetch odds, analyze the next matches and send alerts.

Usage: python -m scripts.refresh_board [--api-url URL] [--internal-token TOKEN]
           [--window-hours N] [--max-matches N] [--force-synthetic] [--skip-ingest]
           [--wait-healthz SECONDS] [--timeout SECONDS] [--json]

Without the option, the address, the token and the number of matches come from ODIE_API_URL,
ODIE_INTERNAL_TOKEN and ODIE_BOARD_MAX_MATCHES.

The exit code is 1 if a request fails. Problems with single matches are listed under `errors`
and do not change it.
"""

import argparse
import json
import os
import sys
import time
from typing import Any

import httpx

DEFAULT_MAX_MATCHES = 8
HEALTHZ_PAUSE_SECONDS = 5
HEALTHZ_TIMEOUT_SECONDS = 10


def _resolve(value: str | None, option: str, env_name: str) -> str:
    """Return the option's value, or else the environment variable. Exits without either."""
    resolved = value or os.getenv(env_name)
    if not resolved:
        raise SystemExit(f"missing {env_name} (provide {option} or set the env var)")
    return resolved


def _resolve_max_matches(value: int | None) -> int:
    if value is not None:
        return value
    text = os.getenv("ODIE_BOARD_MAX_MATCHES") or str(DEFAULT_MAX_MATCHES)
    try:
        return int(text)
    except ValueError:
        raise SystemExit(f"ODIE_BOARD_MAX_MATCHES must be a number, not {text!r}") from None


def _wait_until_healthy(client: httpx.Client, seconds: int) -> bool:
    """Ask until the API answers, for example while its container starts."""
    deadline = time.monotonic() + seconds
    while True:
        remaining = deadline - time.monotonic()
        try:
            # Its own timeout: the client's is meant for a whole refresh.
            timeout = max(1, min(HEALTHZ_TIMEOUT_SECONDS, remaining))
            response = client.get("/api/v1/healthz", timeout=timeout)
            problem = f"status {response.status_code}"
            if response.status_code == 200:
                print("healthz ready", file=sys.stderr)
                return True
        except httpx.HTTPError as error:
            problem = type(error).__name__
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            print(f"healthz not ready after {seconds} s: {problem}", file=sys.stderr)
            return False
        print(f"healthz: {problem}, trying again", file=sys.stderr)
        time.sleep(min(HEALTHZ_PAUSE_SECONDS, remaining))


def _post(client: httpx.Client, path: str, body: dict[str, Any]) -> dict[str, Any]:
    response = client.post(f"/api/v1/internal/{path}", json=body)
    if not response.is_success:
        raise RuntimeError(f"{path} answered {response.status_code}: {response.text}")
    result: dict[str, Any] = response.json()
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Refresh the board of a running Odie API.")
    parser.add_argument("--api-url", help="API base URL (falls back to ODIE_API_URL env)")
    parser.add_argument(
        "--internal-token", help="X-Internal-Token value (falls back to ODIE_INTERNAL_TOKEN env)"
    )
    parser.add_argument("--window-hours", type=int, default=24)
    parser.add_argument(
        "--max-matches",
        type=int,
        help=f"falls back to ODIE_BOARD_MAX_MATCHES env, then {DEFAULT_MAX_MATCHES}",
    )
    parser.add_argument("--force-synthetic", action="store_true", help="do not call The Odds API")
    parser.add_argument(
        "--skip-ingest", "--no-ingest", action="store_true", help="use the odds already stored"
    )
    parser.add_argument(
        "--wait-healthz",
        type=int,
        default=0,
        metavar="SECONDS",
        help="first wait up to this long until the API is up",
    )
    parser.add_argument("--timeout", type=float, default=900, help="seconds per request")
    parser.add_argument("--json", action="store_true", help="print only JSON")
    args = parser.parse_args(argv)
    api_url = _resolve(args.api_url, "--api-url", "ODIE_API_URL")
    internal_token = _resolve(args.internal_token, "--internal-token", "ODIE_INTERNAL_TOKEN")
    max_matches = _resolve_max_matches(args.max_matches)

    results: dict[str, Any] = {"ingest": None, "refresh": None}
    try:
        with httpx.Client(
            base_url=api_url.rstrip("/"),
            headers={"X-Internal-Token": internal_token},
            timeout=args.timeout,
        ) as client:
            if args.wait_healthz > 0 and not _wait_until_healthy(client, args.wait_healthz):
                return 1
            if not args.skip_ingest:
                body = {"force_synthetic": args.force_synthetic}
                results["ingest"] = _post(client, "ingest", body)["summary"]
                if not args.json:
                    print(f"ingest   {json.dumps(results['ingest'])}")
            results["refresh"] = _post(
                client,
                "refresh-board",
                {
                    "window_hours": args.window_hours,
                    "max_matches": max_matches,
                    "force_synthetic": args.force_synthetic,
                    # Done above, or not wanted
                    "skip_ingest": True,
                },
            )
    except (httpx.HTTPError, httpx.InvalidURL, RuntimeError, ValueError) as error:
        print(f"Refresh failed: {type(error).__name__}: {error}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(results, indent=2))
    else:
        for name, value in results["refresh"].items():
            print(f"{name:<24}{value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
