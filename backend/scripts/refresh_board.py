"""Refresh the board of a running API: fetch odds, analyze the next matches and send alerts.

Usage: python -m scripts.refresh_board --api-url URL --internal-token TOKEN [--window-hours N]
           [--max-matches N] [--force-synthetic] [--skip-ingest] [--timeout SECONDS] [--json]

The exit code is 1 if a request fails. Problems with single matches are listed under `errors`
and do not change it.
"""

import argparse
import json
import sys
from typing import Any

import httpx


def _post(client: httpx.Client, path: str, body: dict[str, Any]) -> dict[str, Any]:
    response = client.post(f"/api/v1/internal/{path}", json=body)
    if not response.is_success:
        raise RuntimeError(f"{path} answered {response.status_code}: {response.text}")
    result: dict[str, Any] = response.json()
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Refresh the board of a running Odie API.")
    parser.add_argument("--api-url", required=True, help="e.g. http://localhost:8000")
    parser.add_argument("--internal-token", required=True, help="INTERNAL_API_TOKEN of the API")
    parser.add_argument("--window-hours", type=int, default=24)
    parser.add_argument("--max-matches", type=int, default=8)
    parser.add_argument("--force-synthetic", action="store_true", help="do not call The Odds API")
    parser.add_argument("--skip-ingest", action="store_true", help="use the odds already stored")
    parser.add_argument("--timeout", type=float, default=900, help="seconds per request")
    parser.add_argument("--json", action="store_true", help="print only JSON")
    args = parser.parse_args(argv)

    results: dict[str, Any] = {"ingest": None, "refresh": None}
    try:
        with httpx.Client(
            base_url=args.api_url.rstrip("/"),
            headers={"X-Internal-Token": args.internal_token},
            timeout=args.timeout,
        ) as client:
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
                    "max_matches": args.max_matches,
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
