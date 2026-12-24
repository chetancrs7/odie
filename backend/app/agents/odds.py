"""Calculations on odds ticks that several nodes share."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from app.agents.state import MARKET_GROUPS, OddsTickRef, market_group_of
from app.core.config import get_settings


@dataclass(frozen=True)
class Movement:
    """How far a price moved at the bookmaker where it moved most."""

    bookmaker: str
    opening_price: float
    current_price: float
    min_price: float
    max_price: float
    # (max - min) / min
    movement_pct: float
    # Ticks of all bookmakers
    n_ticks: int


def _prices_by_bookmaker(ticks: Iterable[OddsTickRef]) -> dict[str, list[float]]:
    """Group prices by bookmaker, oldest first."""
    prices: dict[str, list[float]] = defaultdict(list)
    for tick in sorted(ticks, key=lambda tick: tick["timestamp_iso"]):
        prices[tick["bookmaker"]].append(float(tick["price"]))
    return dict(prices)


def measure_movement(ticks: list[OddsTickRef]) -> Movement | None:
    """Measure the movement of one selection, or return None without ticks.

    Bookmakers are never compared with each other: their margins differ, so a gap between
    two of them is not a movement.
    """
    movements = [
        Movement(
            bookmaker=bookmaker,
            opening_price=prices[0],
            current_price=prices[-1],
            min_price=min(prices),
            max_price=max(prices),
            movement_pct=(max(prices) - min(prices)) / min(prices),
            n_ticks=len(ticks),
        )
        for bookmaker, prices in _prices_by_bookmaker(ticks).items()
    ]
    return max(movements, key=lambda movement: movement.movement_pct, default=None)


def has_sufficient_data(ticks: list[OddsTickRef]) -> bool:
    """Return whether there are enough ticks and enough movement to analyze."""
    settings = get_settings()
    movement = measure_movement(ticks)
    return (
        movement is not None
        and movement.n_ticks >= settings.movement_min_ticks
        and movement.movement_pct >= settings.movement_no_signal_threshold
    )


def current_prices(ticks: Iterable[OddsTickRef]) -> dict[str, float]:
    """Return each bookmaker's latest price for one selection."""
    return {bookmaker: prices[-1] for bookmaker, prices in _prices_by_bookmaker(ticks).items()}


def best_current_price(ticks: list[OddsTickRef]) -> float | None:
    """Return the highest price that is still on offer."""
    return max(current_prices(ticks).values(), default=None)


def raw_implied(market_ticks: list[OddsTickRef], selection: str) -> tuple[float, ...] | None:
    """Return `1 / odds` for each selection of the market, in MARKET_GROUPS order.

    The odds are the average of the bookmakers' latest prices, like the `Avg*` columns that
    the quant model was trained on. Returns None if any selection has no price.
    """
    implied = []
    for member in MARKET_GROUPS[market_group_of(selection)]:
        prices = current_prices(tick for tick in market_ticks if tick["market"] == member)
        if not prices:
            return None
        implied.append(len(prices) / sum(prices.values()))
    return tuple(implied)


def implied_probability(market_ticks: list[OddsTickRef], selection: str) -> float:
    """Return the market's probability for a selection.

    Without prices for the whole market the bookmaker margin cannot be removed, so the result
    is slightly too high. Without any price it is 0.5.
    """
    implied = raw_implied(market_ticks, selection)
    if implied:
        index = MARKET_GROUPS[market_group_of(selection)].index(selection)
        return implied[index] / sum(implied)
    prices = current_prices(tick for tick in market_ticks if tick["market"] == selection)
    return len(prices) / sum(prices.values()) if prices else 0.5


def expected_value_pct(probability: float, odds: float) -> float:
    """Return the expected profit in percent of the stake."""
    return round((probability * odds - 1) * 100, 2)
