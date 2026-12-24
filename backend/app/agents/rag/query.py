"""Build the search queries from the graph state."""

from typing import Any

from app.agents.odds import measure_movement
from app.agents.state import OddsTickRef, OdyxState

TITLE_CHARS = 60


def movement_stats(odds_history: list[OddsTickRef]) -> dict[str, Any]:
    """Return the price movement of one selection, or {} without ticks.

    The prices are those of the bookmaker where the price moved most, because prices of
    different bookmakers cannot be compared. `movement_pct` is the signed change from the
    opening to the current price, in percent.
    """
    movement = measure_movement(odds_history)
    if movement is None:
        return {}
    opening, current = movement.opening_price, movement.current_price
    return {
        "opening_price": opening,
        "current_price": current,
        "min_price": movement.min_price,
        "max_price": movement.max_price,
        "movement_pct": round((current / opening - 1) * 100, 2),
        "direction": "down" if current < opening else "up" if current > opening else "flat",
        "n_ticks": movement.n_ticks,
    }


def _sibling_prices(state: OdyxState) -> list[str]:
    """Return the latest prices of the two other selections that changed last."""
    latest = {
        tick["market"]: tick
        for tick in sorted(
            state.get("market_context_ticks", []), key=lambda tick: tick["timestamp_iso"]
        )
        if tick["market"] != state["selection"]
    }
    newest = sorted(latest.values(), key=lambda tick: tick["timestamp_iso"], reverse=True)
    return [f"{tick['market']}@{tick['price']}" for tick in newest[:2]]


def build_precedent_query(state: OdyxState) -> str:
    """Describe the match and its movement, for the search in past movements."""
    parts = []
    match = state.get("match_info")
    if match:
        parts += [f"{match['home_team']} vs {match['away_team']}", f"league {match['league']}"]
    parts.append(f"selection {state['selection']}")

    stats = movement_stats(state.get("odds_history", []))
    if stats:
        parts += [
            f"odds {stats['direction']} from {stats['opening_price']:.3f} "
            f"to {stats['current_price']:.3f} ({stats['movement_pct']:+.1f}%)",
            f"range {stats['min_price']:.2f}-{stats['max_price']:.2f}",
            f"n_ticks {stats['n_ticks']}",
        ]

    baseline = state.get("quant_baseline") or {}
    favorite = baseline.get("favorite")
    # The model covers 1X2 only. For other markets its favorite has no meaning.
    if state["selection"].startswith("1x2_") and f"{favorite}_prob" in baseline:
        parts.append(f"quant favorite {favorite} (p={baseline[f'{favorite}_prob']:.2f})")

    titles = [item["title"][:TITLE_CHARS] for item in state.get("news_items", [])[:2]]
    if titles:
        parts.append("news hints: " + " | ".join(titles))
    siblings = _sibling_prices(state)
    if siblings:
        parts.append("sibling markets: " + ", ".join(siblings))
    return ", ".join(parts)


def build_news_query(state: OdyxState) -> str:
    """Return keywords for the search in news about other matches."""
    match = state.get("match_info")
    teams = f"{match['home_team']} {match['away_team']} " if match else ""
    return f"{teams}{state['selection']} injury lineup team news"


def precedent_keyword(state: OdyxState) -> str | None:
    """Return a word that precedents of this kind of movement often contain."""
    if movement_stats(state.get("odds_history", [])).get("movement_pct", 0) < -3:
        return "sharp"
    if any("injury" in item["title"].lower() for item in state.get("news_items", [])):
        return "injury"
    return None
