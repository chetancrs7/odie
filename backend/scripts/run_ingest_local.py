"""Run the ingestion Lambda's handler in this process, without the Lambda runtime.

Usage: python -m scripts.run_ingest_local [--force-synthetic] [--now ISO] [--json]

Writes to the DynamoDB table at AWS_ENDPOINT_URL (LocalStack by default). Exits 1 when
live odds were wanted but not available, or when the ticks could not be stored.
"""

import argparse
import importlib
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import SecretStr

from app.core.config import get_settings

BACKEND_DIR = Path(__file__).resolve().parents[1]
# The Lambda zip holds handler.py and ingest_core.py side by side.
LAMBDA_PATHS = (BACKEND_DIR / "lambda" / "fetch_odds", BACKEND_DIR / "app" / "services")


def load_handler() -> Callable[[dict[str, Any], object], dict[str, Any]]:
    """Import lambda_handler the way the Lambda runtime does, as a top-level module."""
    for path in LAMBDA_PATHS:
        if str(path) not in sys.path:
            sys.path.append(str(path))
    handler: Callable[[dict[str, Any], object], dict[str, Any]] = importlib.import_module(
        "handler"
    ).lambda_handler
    return handler


def export_settings() -> None:
    """Expose values from the .env files as environment variables, which the handler reads."""
    for name, value in get_settings():
        if name.startswith(("odds_", "aws_")):
            text = value.get_secret_value() if isinstance(value, SecretStr) else str(value)
            os.environ.setdefault(name.upper(), text)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run odds ingestion without Lambda.")
    parser.add_argument("--force-synthetic", action="store_true", help="never call the Odds API")
    parser.add_argument("--now", metavar="ISO", help="run as if it were this time")
    parser.add_argument("--json", action="store_true", help="print only the JSON summary line")
    args = parser.parse_args()

    export_settings()
    # The handler itself prints the summary as one JSON line.
    summary = load_handler()({"force_synthetic": args.force_synthetic, "now_iso": args.now}, None)

    if not args.json:
        print(
            f"\n{summary['mode']} mode: {summary['events']} events, "
            f"{summary['written']} ticks written, {summary['skipped']} skipped "
            f"in {summary['duration_ms']} ms"
        )
        for error in summary["errors"]:
            print(f"error: {error}")

    stored = summary["written"] + summary["skipped"]
    failed = summary["mode"] == "live" or stored < summary["ticks_generated"]
    return 1 if summary["errors"] and failed else 0


if __name__ == "__main__":
    sys.exit(main())
