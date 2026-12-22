"""Fill the database with realistic, deterministic football data.

Usage: python -m scripts.seed [--reset] [--fast] [--count 50]

All randomness comes from random.Random(42), so every run produces the same rows. Dates
are relative to the time of the run, and no odds or news are dated in the future.
"""

import argparse
import random
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from sqlalchemy import func, select

from app.db.models import Analysis, Match, NewsItem, OddsTick, Precedent
from app.db.session import SessionFactory
from app.services.embeddings import embed_batch

BACKEND_DIR = Path(__file__).resolve().parents[1]
SEED = 42

TEAMS = {
    "EPL": [
        "Arsenal",
        "Chelsea",
        "Liverpool",
        "Manchester City",
        "Manchester United",
        "Tottenham",
        "Newcastle",
        "Aston Villa",
    ],
    "La Liga": [
        "Real Madrid",
        "Barcelona",
        "Atletico Madrid",
        "Sevilla",
        "Real Sociedad",
        "Villarreal",
    ],
    "Serie A": ["Juventus", "Inter", "AC Milan", "Napoli", "Roma", "Lazio"],
    "Bundesliga": [
        "Bayern Munich",
        "Borussia Dortmund",
        "RB Leipzig",
        "Bayer Leverkusen",
        "Stuttgart",
    ],
    "Ligue 1": ["PSG", "Marseille", "Lyon", "Monaco", "Lille"],
}

# Kickoffs are spread over this window, in hours relative to now.
FIRST_KICKOFF_HOURS = -2
LAST_KICKOFF_HOURS = 7 * 24
MATCH_DURATION = timedelta(minutes=105)

# Odds open 24h before kickoff, news starts 72h before, and both stop 2h before.
CUTOFF_BEFORE_KICKOFF = timedelta(hours=2)
ODDS_WINDOW = timedelta(hours=22)
NEWS_WINDOW = timedelta(hours=70)

MARKETS = ("1x2_home", "1x2_draw", "1x2_away")
# Bookmaker margin: sharp books take less than recreational ones.
BOOKMAKER_MARGINS = {"Pinnacle": 0.025, "Bet365": 0.055}
MIN_PRICE, MAX_PRICE = 1.20, 6.50

# Fictional players: each team gets its own random combinations of these names.
FIRST_NAMES = ["Luca", "Mateo", "Jonas", "Emil", "Rafael", "Theo", "Nico", "Adrian", "Hugo", "Ivan"]
LAST_NAMES = [
    "Varela",
    "Lindqvist",
    "Moretti",
    "Okafor",
    "Brandt",
    "Delacroix",
    "Santoro",
    "Whitlock",
    "Novak",
    "Ferreira",
]
PLAYERS_PER_TEAM = 5

NEWS_SOURCES = ["BBC Sport", "Sky Sports", "The Athletic", "ESPN", "Reuters"]
NEWS_TEMPLATES = [
    "Manager confirms {player} out for 4-6 weeks with hamstring injury",
    "Reports suggest {player} could be rested for upcoming fixture",
    "{team} confident {player} will be fit despite knock",
    "{team} announce signing of midfielder from rival club",
    "Training ground source: tactical shift expected for {team}",
    "Club statement: {player} returns to full training",
]
NEWS_CONTEXT = "The news comes ahead of the {league} match between {home} and {away}."
NEWS_CLOSERS = [
    "Bookmakers are expected to react once the line-ups are confirmed.",
    "Supporters will be watching the next press conference closely.",
]

PRECEDENTS_PER_LEAGUE = 40
MATCH_PRECEDENT_SHARE = 0.3
# Each sentence is paired with the movement type that it describes.
PRECEDENT_TEMPLATES = [
    (
        "sharp",
        "Sharp move: home odds dropped from {open} to {close} in {minutes} min after team news",
    ),
    ("reverse", "Reverse line movement: public money on home, line moved toward away by {pct}%"),
    ("public", "Public hype pushed Over 2.5 odds against sharp consensus by {pct}%"),
    ("news", "Late injury news moved {market} from {open} to {close} in {minutes} min"),
    ("sharp", "Steam move across 3 sharp books: {market} dropped {pct}% within {minutes} min"),
    ("trap", "Trap: line moved sharply toward away, then reversed fully within {minutes} min"),
    ("none", "No signal: {market} held between {close} and {open} for {minutes} min"),
]
PRECEDENT_MARKETS = ["home win", "draw", "away win", "Over 2.5", "Under 2.5", "BTTS yes"]

BOARD_VERDICTS = ["VALUE", "TRAP_PASS", "WAIT", "NO_SIGNAL", "VALUE", "TRAP_PASS"]
VERDICT_MOVEMENTS = {"VALUE": "sharp", "TRAP_PASS": "trap", "WAIT": "news", "NO_SIGNAL": "none"}


def random_uuid(rng: random.Random) -> UUID:
    """Return a valid version 4 UUID drawn from the seeded generator."""
    return UUID(int=rng.getrandbits(128), version=4)


def to_decimal(value: float, places: int) -> Decimal:
    """Round a float to the scale of its NUMERIC column."""
    return Decimal(f"{value:.{places}f}")


def data_cutoff(match: Match, now: datetime) -> datetime:
    """Return the latest time this match's odds and news may carry.

    Normally 2h before kickoff. For later matches it is now, which shifts their whole
    odds and news windows back so that nothing is dated in the future.
    """
    return min(match.kickoff_utc - CUTOFF_BEFORE_KICKOFF, now)


def build_matches(rng: random.Random, now: datetime, count: int) -> list[Match]:
    """Create fixtures that rotate through the leagues in kickoff order."""
    leagues = list(TEAMS)
    hours_per_match = (LAST_KICKOFF_HOURS - FIRST_KICKOFF_HOURS) / count
    matches = []
    for index in range(count):
        league = leagues[index % len(leagues)]
        home_team, away_team = rng.sample(TEAMS[league], 2)
        # One random kickoff per equal slice of the window gives an even spread.
        offset_hours = FIRST_KICKOFF_HOURS + hours_per_match * (index + rng.random())
        kickoff = now + timedelta(minutes=round(offset_hours * 60))
        if kickoff > now:
            status = "scheduled"
        elif now - kickoff < MATCH_DURATION:
            status = "live"
        else:
            status = "finished"
        matches.append(
            Match(
                id=random_uuid(rng),
                external_id=f"seed:{index:04d}",
                league=league,
                home_team=home_team,
                away_team=away_team,
                kickoff_utc=kickoff,
                status=status,
            )
        )
    return matches


def build_odds_ticks(rng: random.Random, now: datetime, matches: list[Match]) -> list[OddsTick]:
    """Create an opening price and a random walk per match, market and bookmaker."""
    ticks = []
    for match in matches:
        # Draw one set of true probabilities so the three 1X2 prices are consistent.
        draw = rng.uniform(0.22, 0.30)
        home = (1 - draw) * rng.uniform(0.28, 0.75)
        probabilities = {"1x2_home": home, "1x2_draw": draw, "1x2_away": 1 - draw - home}
        opening_time = data_cutoff(match, now) - ODDS_WINDOW
        has_closed = match.kickoff_utc < now + timedelta(hours=1)

        for market in MARKETS:
            for bookmaker, margin in BOOKMAKER_MARGINS.items():
                price = 1 / (probabilities[market] * (1 + margin))
                timestamp = opening_time
                follow_ups = rng.randint(2, 6)
                for step in range(follow_ups + 1):
                    if step > 0:
                        price *= 1 + rng.uniform(-0.03, 0.03)
                        timestamp += timedelta(minutes=rng.randint(30, 120))
                    price = min(max(price, MIN_PRICE), MAX_PRICE)
                    ticks.append(
                        OddsTick(
                            match_id=match.id,
                            market=market,
                            bookmaker=bookmaker,
                            price=to_decimal(price, 3),
                            timestamp=timestamp,
                            is_opening=step == 0,
                            is_closing=step == follow_ups and has_closed,
                        )
                    )
    return ticks


def build_news_items(
    rng: random.Random, now: datetime, matches: list[Match], fast: bool
) -> list[NewsItem]:
    """Create two or three embedded news stories per match."""
    players = {
        team: [
            f"{rng.choice(FIRST_NAMES)} {last_name}"
            for last_name in rng.sample(LAST_NAMES, PLAYERS_PER_TEAM)
        ]
        for teams in TEAMS.values()
        for team in teams
    }
    window_minutes = int(NEWS_WINDOW.total_seconds() // 60)
    items: list[NewsItem] = []
    for match in matches:
        story_count = rng.choices([2, 3], weights=[1, 4])[0]
        for template in rng.sample(NEWS_TEMPLATES, story_count):
            team = rng.choice([match.home_team, match.away_team])
            title = template.format(team=team, player=rng.choice(players[team]))
            context = NEWS_CONTEXT.format(
                league=match.league, home=match.home_team, away=match.away_team
            )
            sentences = [f"{title}.", context]
            if rng.random() < 0.5:
                sentences.append(rng.choice(NEWS_CLOSERS))
            age = timedelta(minutes=rng.randint(0, window_minutes))
            items.append(
                NewsItem(
                    match_id=match.id,
                    source=rng.choice(NEWS_SOURCES),
                    title=title,
                    body=" ".join(sentences),
                    url=f"https://example.com/news/{len(items) + 1}",
                    published_at=data_cutoff(match, now) - age,
                )
            )
    embeddings = embed_batch([item.body for item in items], fast)
    for item, embedding in zip(items, embeddings, strict=True):
        item.embedding = embedding
    return items


def build_precedents(rng: random.Random, matches: list[Match], fast: bool) -> list[Precedent]:
    """Create embedded line-movement precedents for every league."""
    precedents = []
    for league in TEAMS:
        match_ids = [match.id for match in matches if match.league == league]
        for _ in range(PRECEDENTS_PER_LEAGUE):
            movement_type, template = rng.choice(PRECEDENT_TEMPLATES)
            opening = rng.uniform(1.60, 4.00)
            # Flat lines barely move; every other template describes a real drop.
            drop = 0.015 if movement_type == "none" else rng.uniform(0.04, 0.15)
            summary = template.format(
                open=f"{opening:.2f}",
                close=f"{opening * (1 - drop):.2f}",
                pct=f"{drop * 100:.1f}",
                minutes=rng.randint(5, 120),
                market=rng.choice(PRECEDENT_MARKETS),
            )
            is_match_specific = rng.random() < MATCH_PRECEDENT_SHARE
            precedents.append(
                Precedent(
                    match_id=rng.choice(match_ids) if is_match_specific and match_ids else None,
                    league=league,
                    movement_type=movement_type,
                    summary=summary,
                )
            )
    embeddings = embed_batch([precedent.summary for precedent in precedents], fast)
    for precedent, embedding in zip(precedents, embeddings, strict=True):
        precedent.embedding = embedding
    return precedents


def pick_board_matches(now: datetime, matches: list[Match]) -> list[Match]:
    """Pick upcoming matches for today's board, one per league where possible."""
    upcoming = sorted(
        (match for match in matches if match.kickoff_utc > now), key=lambda m: m.kickoff_utc
    )
    next_day = [match for match in upcoming if match.kickoff_utc <= now + timedelta(hours=24)]
    # Reversed, so the soonest match of each league is the one that is kept.
    first_per_league = {match.league: match for match in reversed(next_day)}
    picks = sorted(first_per_league.values(), key=lambda m: m.kickoff_utc)
    # Fill the remaining places with the soonest matches that are not picked yet.
    picks += [match for match in upcoming if match not in picks]
    return picks[: len(BOARD_VERDICTS)]


def build_analyses(rng: random.Random, now: datetime, matches: list[Match]) -> list[Analysis]:
    """Create the placeholder analyses shown on today's board."""
    analyses = []
    # With a very small --count there can be fewer matches than verdicts.
    for verdict, match in zip(BOARD_VERDICTS, pick_board_matches(now, matches), strict=False):
        confidence = round(rng.uniform(0.55, 0.85), 3)
        ev_pct = round(rng.uniform(-4, 6), 2)
        analyses.append(
            Analysis(
                id=random_uuid(rng),
                match_id=match.id,
                market="1x2_home",
                depth_mode="deep",
                verdict=verdict,
                confidence=to_decimal(confidence, 3),
                ev_pct=to_decimal(ev_pct, 2),
                report_json={
                    "match_id": str(match.id),
                    "match_label": f"{match.home_team} vs {match.away_team}",
                    "league": match.league,
                    "market": "1x2_home",
                    "verdict": verdict,
                    "confidence": confidence,
                    "ev_pct": ev_pct,
                    "summary": (
                        "Placeholder analysis — will be replaced by the daily refresh job "
                        "in Phase 7."
                    ),
                    "bull_case": ["..."],
                    "bear_case": ["..."],
                    "risk_notes": ["..."],
                    "movement": {
                        "type": VERDICT_MOVEMENTS[verdict],
                        "direction": "home",
                        "confidence": 0.72,
                    },
                    "citations": [],
                    "is_placeholder": True,
                },
                latency_ms=rng.randint(8000, 18000),
                token_cost=to_decimal(rng.uniform(0.001, 0.005), 4),
                share_token=random_uuid(rng).hex,
            )
        )
    return analyses


def positive_int(value: str) -> int:
    """Argparse type for a whole number of at least 1."""
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed the Odie database.")
    parser.add_argument("--reset", action="store_true", help="delete all data first")
    parser.add_argument(
        "--fast", action="store_true", help="use hash-based embeddings instead of the real model"
    )
    parser.add_argument("--count", type=positive_int, default=50, help="number of matches")
    args = parser.parse_args()
    started = time.perf_counter()

    if not args.reset:
        with SessionFactory() as session:
            if session.scalar(select(func.count()).select_from(Match)):
                print("already seeded, exiting")
                return 0

    # Build everything, including the slow embeddings, before touching the database,
    # so a failure here (such as a failed model download) cannot leave it empty.
    rng = random.Random(SEED)
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    matches = build_matches(rng, now, args.count)
    ticks = build_odds_ticks(rng, now, matches)
    analyses = build_analyses(rng, now, matches)
    news_items = build_news_items(rng, now, matches, args.fast)
    precedents = build_precedents(rng, matches, args.fast)

    if args.reset:
        reset = subprocess.run([sys.executable, "-m", "scripts.reset_db"], cwd=BACKEND_DIR)
        if reset.returncode != 0:
            return reset.returncode

    # One transaction, so a failure cannot leave a half-seeded database.
    with SessionFactory.begin() as session:
        session.add_all(matches)
        session.flush()
        for rows in (ticks, news_items, precedents, analyses):
            session.add_all(rows)

    print("Seed complete:")
    for name, total in (
        ("matches", len(matches)),
        ("odds_ticks", len(ticks)),
        ("news_items", len(news_items)),
        ("precedents", len(precedents)),
        ("analyses", len(analyses)),
    ):
        print(f"  {name:<11} {total}")
    print(f"  time        {time.perf_counter() - started:.1f}s")
    print(f"  embeddings  {'fast (hash-based)' if args.fast else 'real model'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
