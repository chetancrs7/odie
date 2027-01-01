"""The math behind the bet slip: expected value, stake size, exposure and correlated legs.

Pure functions without I/O, settings or an LLM, so the same input always gives the same result.

- `current_best_odds` is the best price on offer now: each bookmaker's latest price, and the
  highest of those. An older, higher price can no longer be taken, so it does not count.
  `app.agents.odds.best_current_price`, which the risk manager uses, follows the same rule.
- Only pairs of selections of the same match are correlated. The rules are fixed. Their
  directions were checked against 3,504 results of five leagues (2023/24 and 2024/25).
- Correlation is reported, but not turned into a number. The probability that all legs of a
  bet win is unknown, so such a bet gets no expected value and no stake.
"""

from itertools import combinations
from typing import Any

# These two mirror the defaults of the `kelly_*` and `bankroll_*` settings, which are reserved
# for later and have no effect yet. Future work: accept overrides as parameters.
BANKROLL_BAND_REPRESENTATIVE = {
    "small": 200.0,
    "medium": 1000.0,
    "large": 5000.0,
}
KELLY_MULTIPLIERS = {
    "conservative": 0.25,
    "balanced": 0.5,
    "aggressive": 1.0,
}

VALID_SELECTIONS = frozenset(
    {
        "1x2_home",
        "1x2_draw",
        "1x2_away",
        "ou25_over",
        "ou25_under",
        "btts_yes",
        "btts_no",
    }
)

MUTUALLY_EXCLUSIVE_PAIRS: list[tuple[frozenset[str], str]] = [
    (
        frozenset({"1x2_home", "1x2_draw"}),
        "Home win and draw are mutually exclusive and cannot both occur.",
    ),
    (
        frozenset({"1x2_home", "1x2_away"}),
        "Home win and away win are mutually exclusive and cannot both occur.",
    ),
    (
        frozenset({"1x2_draw", "1x2_away"}),
        "Draw and away win are mutually exclusive and cannot both occur.",
    ),
    (
        frozenset({"ou25_over", "ou25_under"}),
        "Over 2.5 and under 2.5 are mutually exclusive and cannot both occur.",
    ),
    (
        frozenset({"btts_yes", "btts_no"}),
        "BTTS yes and no are mutually exclusive and cannot both occur.",
    ),
]

# These occur together more often than if they were independent.
POSITIVE_PAIRS: list[tuple[frozenset[str], str]] = [
    (
        frozenset({"1x2_home", "ou25_over"}),
        "Home win + over 2.5 are positively correlated: high-scoring matches rarely end level.",
    ),
    (
        frozenset({"1x2_away", "ou25_over"}),
        "Away win + over 2.5 are positively correlated: high-scoring matches rarely end level.",
    ),
    (
        frozenset({"1x2_home", "btts_no"}),
        "Home win + BTTS no often occur together (1-0, 2-0).",
    ),
    (
        frozenset({"1x2_away", "btts_no"}),
        "Away win + BTTS no often occur together (0-1, 0-2).",
    ),
    (
        frozenset({"1x2_draw", "ou25_under"}),
        "Draw + under 2.5 are positively correlated: most draws end 0-0 or 1-1.",
    ),
    (
        frozenset({"1x2_draw", "btts_yes"}),
        "Draw + BTTS yes often occur together: every draw except 0-0 has both teams scoring.",
    ),
    (
        frozenset({"ou25_over", "btts_yes"}),
        "Over 2.5 + BTTS yes are positively correlated: many goals usually mean both teams score.",
    ),
    (
        frozenset({"ou25_under", "btts_no"}),
        "Under 2.5 + BTTS no are positively correlated: every score under 2.5 except 1-1.",
    ),
]

# These occur together less often than if they were independent.
NEGATIVE_PAIRS: list[tuple[frozenset[str], str]] = [
    (
        frozenset({"1x2_home", "btts_yes"}),
        "Home win + BTTS yes are negatively correlated: many home wins are to nil (1-0, 2-0).",
    ),
    (
        frozenset({"1x2_away", "btts_yes"}),
        "Away win + BTTS yes are negatively correlated: many away wins are to nil (0-1, 0-2).",
    ),
    (
        frozenset({"1x2_home", "ou25_under"}),
        "Home win + under 2.5 are negatively correlated: only 1-0 and 2-0 win both.",
    ),
    (
        frozenset({"1x2_away", "ou25_under"}),
        "Away win + under 2.5 are negatively correlated: only 0-1 and 0-2 win both.",
    ),
    (
        frozenset({"1x2_draw", "ou25_over"}),
        "Draw + over 2.5 rarely occur together: it takes 2-2 or higher.",
    ),
    (
        frozenset({"1x2_draw", "btts_no"}),
        "Draw + BTTS no rarely occur together: only 0-0 wins both.",
    ),
    (
        frozenset({"ou25_under", "btts_yes"}),
        "Under 2.5 + BTTS yes rarely occur together: only 1-1 wins both.",
    ),
    (
        frozenset({"ou25_over", "btts_no"}),
        "Over 2.5 + BTTS no rarely occur together: one team must score every goal (3-0, 4-0).",
    ),
]

_RELATIONS = {
    pair: (relation, message)
    for relation, pairs in (
        ("mutually_exclusive", MUTUALLY_EXCLUSIVE_PAIRS),
        ("positive", POSITIVE_PAIRS),
        ("negative", NEGATIVE_PAIRS),
    )
    for pair, message in pairs
}

MAX_SUMMARY_LENGTH = 399


def compute_ev_pct(prob: float, odds: float) -> float:
    """Return the expected profit in percent of the stake."""
    return (prob * odds - 1.0) * 100


def compute_value_lost_pct(user_odds: float, best_odds: float) -> float:
    """Return how far the user's odds are below the best ones. Negative if they are better."""
    return (best_odds - user_odds) / best_odds * 100


def compute_kelly_raw(prob: float, odds: float) -> float:
    """Return the full Kelly fraction of the bankroll. 0 without an edge."""
    b = odds - 1.0
    if b <= 0:
        return 0.0
    return max(0.0, (prob * b - (1.0 - prob)) / b)


def compute_kelly_scaled(kelly_raw: float, appetite: str) -> float:
    """Return the part of the Kelly fraction that fits the appetite. Unknown ones are balanced."""
    return kelly_raw * KELLY_MULTIPLIERS.get(appetite, KELLY_MULTIPLIERS["balanced"])


def compute_suggested_stake_pct(kelly_scaled: float, max_exposure_pct: float) -> float:
    """Return the stake as a fraction of the bankroll, never above the user's maximum."""
    return min(kelly_scaled, max_exposure_pct)


def compute_suggested_stake_amount(stake_pct: float, bankroll_band: str | None) -> float | None:
    """Return the stake as an amount, or None if the bankroll is unknown."""
    bankroll = BANKROLL_BAND_REPRESENTATIVE.get(bankroll_band or "")
    return None if bankroll is None else stake_pct * bankroll


def compute_stake_pct(stake: float | None, bankroll_band: str | None) -> float | None:
    """Return the user's own stake as a fraction of the bankroll, or None if unknown."""
    bankroll = BANKROLL_BAND_REPRESENTATIVE.get(bankroll_band or "")
    return None if stake is None or bankroll is None else stake / bankroll


def current_best_odds(odds_history: list[dict[str, Any]]) -> float | None:
    """Return the highest of the bookmakers' latest prices, or None without ticks.

    If a bookmaker has two ticks with the same timestamp, the later one in the list counts.
    """
    latest: dict[str, float] = {}
    for tick in sorted(odds_history, key=lambda tick: (tick["timestamp_iso"], tick["bookmaker"])):
        latest[tick["bookmaker"]] = float(tick["price"])
    return max(latest.values(), default=None)


def detect_correlations(selections: list[str]) -> tuple[list[dict[str, Any]], list[str]]:
    """Return a flag for each correlated pair, and a note for each unknown selection.

    A flag is `{"pair": [s1, s2], "relation": ..., "message": ...}`. Pairs are sorted and
    occur once, however often a selection is repeated.
    """
    # Unknown selections are text from the user, so only a short part is repeated.
    unknown = dict.fromkeys(str(s)[:40] for s in selections if s not in VALID_SELECTIONS)
    warnings = [f"Unknown selection in legs: {name}" for name in unknown]

    flags = []
    for pair in combinations(sorted(VALID_SELECTIONS.intersection(selections)), 2):
        if frozenset(pair) in _RELATIONS:
            relation, message = _RELATIONS[frozenset(pair)]
            flags.append({"pair": list(pair), "relation": relation, "message": message})
    return flags, warnings


def _build_summary(assessment: dict[str, Any]) -> str:
    """Describe an assessment in at most 399 characters."""
    if assessment["status"] == "multi_partial":
        parts = [
            f"Multi-leg bet ({assessment['legs_count']} additional leg(s)): correlation "
            "analysis only; full EV requires analyzing all legs."
        ]
        if assessment["mutually_exclusive"]:
            parts.append("⚠ Contains mutually exclusive selections.")
        if assessment["correlation_flags"]:
            parts.append(f"{len(assessment['correlation_flags'])} correlation finding(s).")
        return _join(parts)

    odds, ev_pct = assessment["user_odds"], assessment["ev_pct"]
    if ev_pct is None:
        return f"At odds of {odds:.2f}, EV could not be computed (no probability estimate)."

    parts = [f"At odds of {odds:.2f}, EV is {ev_pct:+.2f}%."]
    best_odds, value_lost = assessment["best_odds"], assessment["value_lost_pct"]
    if value_lost is not None and value_lost > 0.5:
        parts.append(
            f"Best available is {best_odds:.2f}, so you're losing {value_lost:.1f}% of value."
        )
    elif value_lost is not None and value_lost < -0.5:
        parts.append(f"Your odds beat the current best {best_odds:.2f}.")

    appetite, stake_pct = assessment["appetite"], assessment["suggested_stake_pct"]
    if assessment["over_exposure"]:
        parts.append(f"Stake exceeds the {appetite} profile's max exposure cap.")
    elif stake_pct:
        parts.append(f"Suggested stake: {stake_pct * 100:.2f}% of bankroll ({appetite} profile).")
    elif ev_pct <= 0:
        parts.append("No stake suggested because EV is not positive at these odds.")

    if best_odds is None:
        parts.append("No best-odds reference available.")
    return _join(parts)


def _join(parts: list[str]) -> str:
    text = " ".join(parts)
    return text if len(text) <= MAX_SUMMARY_LENGTH else text[: MAX_SUMMARY_LENGTH - 1] + "…"


def assess_portfolio(
    *,
    selection: str,
    user_odds: float,
    best_odds: float | None,
    prob: float | None,
    stake: float | None,
    bet_type: str,
    legs: list[dict[str, Any]],
    appetite: str,
    bankroll_band: str | None,
    max_exposure_pct: float,
    match_id: str | None = None,
) -> dict[str, Any]:
    """Assess the user's bet and return the fields of a `PortfolioAssessment`.

    A leg belongs to the analyzed match, unless it names another `match_id`. Such a leg is
    counted, but not checked for correlation.
    """
    notes: list[str] = []
    result: dict[str, Any] = {
        "status": "ok",
        "selection": selection,
        "user_odds": user_odds,
        "best_odds": best_odds,
        "value_lost_pct": None,
        "ev_pct": None,
        "ev_best_pct": None,
        "kelly_fraction_raw": None,
        "kelly_fraction": None,
        "suggested_stake": None,
        "suggested_stake_pct": None,
        "suggested_stake_amount": None,
        "current_stake_pct": None,
        "over_exposure": False,
        "bet_type": bet_type,
        "legs_count": len(legs),
        "appetite": appetite,
        "bankroll_band": bankroll_band,
        "correlation_flags": [],
        "mutually_exclusive": False,
        "notes": notes,
        "summary": "",
    }

    if legs:
        _assess_legs(result, selection, legs, match_id)
    else:
        if bet_type == "multi":
            notes.append("bet_type='multi' but no legs provided, treating as single.")
        _assess_price(result, prob, max_exposure_pct)
        _assess_exposure(result, stake, max_exposure_pct)
    result["summary"] = _build_summary(result)
    return result


def _assess_legs(
    result: dict[str, Any], selection: str, legs: list[dict[str, Any]], match_id: str | None
) -> None:
    selections, elsewhere = [selection], 0
    for leg in legs:
        if not isinstance(leg, dict):
            continue
        leg_match = leg.get("match_id")
        if match_id and leg_match and str(leg_match).lower() != match_id.lower():
            elsewhere += 1
        elif leg.get("selection"):
            selections.append(str(leg["selection"]))

    flags, warnings = detect_correlations(selections)
    result["status"] = "multi_partial"
    result["correlation_flags"] = flags
    result["mutually_exclusive"] = any(flag["relation"] == "mutually_exclusive" for flag in flags)
    result["notes"] += warnings
    if elsewhere:
        result["notes"].append(
            f"{elsewhere} leg(s) from other matches were not checked for correlation."
        )
    result["notes"].append(
        "Multi-leg bet detected. Only correlation analysis is available; full parlay EV "
        "requires analyzing all legs individually."
    )


def _assess_price(result: dict[str, Any], prob: float | None, max_exposure_pct: float) -> None:
    """Compare the user's odds with the probability and the best price, and suggest a stake."""
    if prob is None:
        result["notes"].append("No probability estimate available, cannot compute EV.")
        return

    user_odds, best_odds = result["user_odds"], result["best_odds"]
    result["ev_pct"] = round(compute_ev_pct(prob, user_odds), 2)
    if best_odds is not None:
        result["ev_best_pct"] = round(compute_ev_pct(prob, best_odds), 2)
        result["value_lost_pct"] = round(compute_value_lost_pct(user_odds, best_odds), 2)

    if result["ev_pct"] <= 0:
        result["notes"].append("No stake suggested because EV is not positive at these odds.")
        return
    raw = compute_kelly_raw(prob, user_odds)
    scaled = compute_kelly_scaled(raw, result["appetite"])
    stake_pct = compute_suggested_stake_pct(scaled, max_exposure_pct)
    amount = compute_suggested_stake_amount(stake_pct, result["bankroll_band"])
    result["kelly_fraction_raw"] = round(raw, 4)
    result["kelly_fraction"] = round(scaled, 4)
    result["suggested_stake_pct"] = round(stake_pct, 4)
    if amount is not None:
        result["suggested_stake_amount"] = result["suggested_stake"] = round(amount, 2)


def _assess_exposure(result: dict[str, Any], stake: float | None, max_exposure_pct: float) -> None:
    """Compare the user's own stake with the maximum in their profile."""
    if stake is None:
        return
    stake_pct = compute_stake_pct(stake, result["bankroll_band"])
    if stake_pct is None:
        result["notes"].append("Stake provided but no bankroll band set, cannot check exposure.")
        return
    result["current_stake_pct"] = round(stake_pct, 4)
    if stake_pct > max_exposure_pct:
        result["over_exposure"] = True
        result["notes"].append(
            f"Your stake is {stake_pct * 100:.1f}% of your bankroll, exceeding the "
            f"{max_exposure_pct * 100:.1f}% cap for your profile."
        )
