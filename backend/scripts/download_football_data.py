"""Download league results and odds from football-data.co.uk.

Usage: python -m scripts.download_football_data [--force]

Files that already exist are kept unless --force is given. QUANT_SKIP_NETWORK=1 turns
downloading off. Exits 1 if any file could not be downloaded.
"""

import argparse
import os
import sys
import time
from pathlib import Path

import httpx

from app.core.config import BACKEND_DIR

BASE_URL = "https://www.football-data.co.uk/mmz4281/{season}/{division}.csv"
DATA_DIR = BACKEND_DIR / "data" / "football-data"

SEASONS = ("2425", "2324")
DIVISIONS = {
    "E0": "EPL",
    "SP1": "La Liga",
    "I1": "Serie A",
    "D1": "Bundesliga",
    "F1": "Ligue 1",
}
RETRY_DELAY_SECONDS = 2


def fetch_csv(client: httpx.Client, url: str) -> bytes:
    """Return the CSV at `url`, retrying once. Raises httpx.HTTPError or ValueError."""
    try:
        response = client.get(url).raise_for_status()
    except httpx.HTTPError:
        time.sleep(RETRY_DELAY_SECONDS)
        response = client.get(url).raise_for_status()
    # An error page served with status 200 must not end up in the cache.
    if b"HomeTeam" not in response.content.split(b"\n", 1)[0]:
        raise ValueError("the response is not a results CSV")
    return response.content


def download_all(data_dir: Path = DATA_DIR, force: bool = False) -> dict[str, int]:
    """Download every season and division that is not cached yet, and count the outcomes."""
    summary = {"downloaded": 0, "cached": 0, "failed": 0}
    skip_network = os.getenv("QUANT_SKIP_NETWORK") == "1"
    data_dir.mkdir(parents=True, exist_ok=True)

    with httpx.Client(timeout=30, follow_redirects=True) as client:
        for season in SEASONS:
            for division, league in DIVISIONS.items():
                target = data_dir / f"{season}_{division}.csv"
                label = f"{target.name:<14} {league:<11}"
                if not force and target.exists() and target.stat().st_size > 0:
                    summary["cached"] += 1
                    print(f"{label} cached")
                    continue
                if skip_network:
                    summary["failed"] += 1
                    print(f"{label} not downloaded: QUANT_SKIP_NETWORK=1")
                    continue
                try:
                    content = fetch_csv(client, BASE_URL.format(season=season, division=division))
                except (httpx.HTTPError, ValueError) as error:
                    summary["failed"] += 1
                    print(f"{label} FAILED: {error}")
                    continue
                target.write_bytes(content)
                summary["downloaded"] += 1
                print(f"{label} downloaded, {len(content) / 1024:.0f} KB")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Download football-data.co.uk CSVs.")
    parser.add_argument("--force", action="store_true", help="download files that already exist")
    args = parser.parse_args()

    summary = download_all(force=args.force)
    print("\n" + ", ".join(f"{name}: {count}" for name, count in summary.items()))
    return 1 if summary["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
