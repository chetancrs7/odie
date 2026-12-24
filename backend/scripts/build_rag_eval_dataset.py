"""Build the dataset for the retrieval evals from the seeded database.

Usage: python -m scripts.build_rag_eval_dataset [--out evals/rag_dataset.json] [--count 8]

The labels come from simple rules and never from the search itself:

- Precedents: every precedent of the type that fits the movement. That is `news` if there was
  news about the match within 24 hours before kickoff, else `sharp` if the odds fell and
  `public` if they rose.
- News: every story about another match in the same league that names one of the two teams.

The IDs belong to one database. The seed always creates the same ones after a reset, so the
dataset stays valid for `make db-seed-reset`. Build it again after changing the data.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.agents.odds import has_sufficient_data
from app.agents.rag.query import movement_stats
from app.agents.state import SELECTIONS, OddsTickRef
from app.core.config import get_settings
from app.db.models import Match, NewsItem, OddsTick, Precedent
from app.db.session import SessionFactory

BACKEND_DIR = Path(__file__).resolve().parents[1]
RECENT_NEWS = timedelta(hours=24)


def pick_selection(session: Session, match: Match) -> tuple[str, dict[str, Any]] | None:
    """Return the first selection whose odds rose or fell enough, with its movement.

    Odds that moved and came back have no direction, so they cannot be labeled.
    """
    minimum_pct = get_settings().movement_no_signal_threshold * 100
    for selection in SELECTIONS:
        ticks = session.scalars(
            select(OddsTick)
            .where(OddsTick.match_id == match.id, OddsTick.market == selection)
            .order_by(OddsTick.timestamp, OddsTick.id)
        )
        history = [
            OddsTickRef(
                market=tick.market,
                bookmaker=tick.bookmaker,
                price=f"{tick.price:.3f}",
                timestamp_iso=tick.timestamp.isoformat(),
                is_opening=tick.is_opening,
                is_closing=tick.is_closing,
            )
            for tick in ticks
        ]
        movement = movement_stats(history)
        if has_sufficient_data(history) and abs(movement["movement_pct"]) >= minimum_pct:
            return selection, movement
    return None


def build_item(session: Session, match: Match) -> dict[str, Any] | None:
    """Label one match, or return None if it has no usable odds or no correct answers."""
    picked = pick_selection(session, match)
    if picked is None:
        return None
    selection, movement = picked

    latest_news = session.scalar(
        select(func.max(NewsItem.published_at)).where(
            NewsItem.match_id == match.id, NewsItem.published_at <= match.kickoff_utc
        )
    )
    if latest_news is None:
        return None
    if match.kickoff_utc - latest_news <= RECENT_NEWS:
        movement_type = "news"
    else:
        movement_type = "sharp" if movement["direction"] == "down" else "public"

    precedents = session.scalars(
        select(Precedent.id).where(Precedent.movement_type == movement_type).order_by(Precedent.id)
    ).all()
    candidates = session.execute(
        select(NewsItem.id, NewsItem.title)
        .join(Match, NewsItem.match_id == Match.id)
        .where(Match.league == match.league, Match.id != match.id)
        .order_by(NewsItem.id)
    ).all()
    news = [
        news_id
        for news_id, title in candidates
        if match.home_team in title or match.away_team in title
    ]
    if not precedents or not news:
        return None
    return {
        "match_id": str(match.id),
        "selection": selection,
        "expected_movement_type": movement_type,
        "expected_precedent_ids": list(precedents),
        "expected_news_ids": news,
        # The number of rows that the search chooses from, to compare it with random picks
        "precedent_pool": session.scalar(select(func.count(Precedent.id))),
        "news_pool": len(candidates),
        "notes": (
            f"{match.home_team} vs {match.away_team}: {selection} odds "
            f"{movement['movement_pct']:+.1f}%, expecting '{movement_type}' precedents"
        ),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the dataset for the retrieval evals.")
    parser.add_argument(
        "--out", type=Path, default=BACKEND_DIR / get_settings().rag_eval_dataset_path
    )
    parser.add_argument("--count", type=int, default=8, help="number of matches (default 8)")
    args = parser.parse_args(argv)

    items: list[dict[str, Any]] = []
    try:
        with SessionFactory() as session:
            for match in session.scalars(select(Match).order_by(Match.kickoff_utc, Match.id)):
                if len(items) == args.count:
                    break
                item = build_item(session, match)
                if item:
                    items.append(item)
    except SQLAlchemyError as error:
        print(f"Could not read the database ({type(error).__name__}).", file=sys.stderr)
        return 1
    if len(items) < args.count:
        print(
            f"Only {len(items)} of {args.count} matches can be used. Is the database seeded?",
            file=sys.stderr,
        )
        return 1

    args.out.parent.mkdir(parents=True, exist_ok=True)
    # One item per line, so that long ID lists do not fill the file.
    lines = ",\n".join(json.dumps(item, ensure_ascii=False) for item in items)
    args.out.write_text(f"[\n{lines}\n]\n", encoding="utf-8", newline="\n")
    print(f"Wrote {len(items)} items to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
