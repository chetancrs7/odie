"""Feature engineering for the quant model, shared by training and inference.

Pure pandas and numpy: no I/O, no randomness and no clock. The names in FEATURE_NAMES and
their order are part of the model contract, so changing either requires retraining.
"""

import math
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
import pandas as pd

FEATURE_NAMES: tuple[str, ...] = (
    "home_form_5",
    "away_form_5",
    "home_form_5_goals_for",
    "home_form_5_goals_against",
    "away_form_5_goals_for",
    "away_form_5_goals_against",
    "home_rest_days",
    "away_rest_days",
    "implied_home",
    "implied_draw",
    "implied_away",
    "implied_overround",
    "home_is_favorite",
    "league_code",
)

# Class order everywhere: index 0 is a home win, 1 a draw, 2 an away win.
CLASS_LABELS: tuple[str, ...] = ("H", "D", "A")

LEAGUE_CODES: dict[str, int] = {
    "EPL": 0,
    "La Liga": 1,
    "Serie A": 2,
    "Bundesliga": 3,
    "Ligue 1": 4,
}

# Rough long-run result shares, for predictions without any odds.
IMPLIED_BASELINE: dict[str, float] = {"home": 0.45, "draw": 0.27, "away": 0.28}

FORM_WINDOW = 5
MAX_REST_DAYS = 14
DEFAULT_REST_DAYS = 7

# Stands in for a team without earlier matches. Training and inference must agree on it.
DEFAULT_FORM: dict[str, float] = {
    "form_5": 1.5,
    "goals_for_5": 1.4,
    "goals_against_5": 1.3,
    "rest_days": float(DEFAULT_REST_DAYS),
}

# Football-data.co.uk column triples in order of preference: market average, Pinnacle, Bet365.
ODDS_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("AvgH", "AvgD", "AvgA"),
    ("PSH", "PSD", "PSA"),
    ("B365H", "B365D", "B365A"),
)

_FORM_STATS = ("form_5", "goals_for_5", "goals_against_5")


def normalize_implied_odds(
    home_odds: float | None, draw_odds: float | None, away_odds: float | None
) -> tuple[float, float, float]:
    """Turn decimal odds into probabilities that sum to 1.

    Returns equal probabilities if any price is missing or not above 1.0.
    """
    raw = []
    for price in (home_odds, draw_odds, away_odds):
        if price is None or not math.isfinite(price) or price <= 1.0:
            return (1 / 3, 1 / 3, 1 / 3)
        raw.append(1 / price)
    total = sum(raw)
    return (raw[0] / total, raw[1] / total, raw[2] / total)


def normalize_probabilities(
    probabilities: Sequence[float] | None,
) -> tuple[float, float, float] | None:
    """Scale three implied probabilities to sum to 1, or return None if they are unusable."""
    if probabilities is None or len(probabilities) != 3:
        return None
    home, draw, away = (float(value) for value in probabilities)
    if not all(math.isfinite(value) and value > 0 for value in (home, draw, away)):
        return None
    total = home + draw + away
    return (home / total, draw / total, away / total)


def _implied_features(df: pd.DataFrame) -> pd.DataFrame:
    """Implied probabilities and bookmaker margin, from the first complete odds source per row."""
    odds = np.full((len(df), 3), np.nan)
    for columns in ODDS_COLUMNS:
        if not set(columns) <= set(df.columns):
            continue
        source = df[list(columns)].apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float)
        usable = np.isfinite(source).all(axis=1) & (source > 1.0).all(axis=1)
        # Never mix sources within a match: the margin would be meaningless.
        fill = usable & np.isnan(odds).any(axis=1)
        odds[fill] = source[fill]

    raw = 1 / odds
    total = raw.sum(axis=1)
    missing = np.isnan(total)
    implied = np.where(missing[:, None], 1 / 3, raw / total[:, None])
    return pd.DataFrame(
        {
            "implied_home": implied[:, 0],
            "implied_draw": implied[:, 1],
            "implied_away": implied[:, 2],
            "implied_overround": np.where(missing, 0.0, total - 1),
        },
        index=df.index,
    )


def _team_matches(df: pd.DataFrame) -> pd.DataFrame:
    """List each match twice, once per team, ordered by date."""
    seasons = df["season"].to_numpy() if "season" in df.columns else ""
    sides = []
    for side, team, scored, conceded in (
        ("home", "home_team", "fthg", "ftag"),
        ("away", "away_team", "ftag", "fthg"),
    ):
        goals_for = df[scored].to_numpy(dtype=float)
        goals_against = df[conceded].to_numpy(dtype=float)
        sides.append(
            pd.DataFrame(
                {
                    "row": np.arange(len(df)),
                    "side": side,
                    "league_code": df["league_code"].to_numpy(),
                    "season": seasons,
                    "team": df[team].to_numpy(),
                    "date": df["date"].to_numpy(),
                    "form_5": np.select(
                        [goals_for > goals_against, goals_for == goals_against], [3.0, 1.0], 0.0
                    ),
                    "goals_for_5": goals_for,
                    "goals_against_5": goals_against,
                }
            )
        )
    matches = pd.concat(sides, ignore_index=True)
    return matches.sort_values(["date", "row", "side"], kind="stable", ignore_index=True)


def _rest_days(matches: pd.DataFrame, keys: list[str]) -> pd.Series:
    days = matches.groupby(keys)["date"].diff().dt.days
    return days.clip(upper=MAX_REST_DAYS).fillna(DEFAULT_REST_DAYS)


_TEAM_KEYS = ["league_code", "season", "team"]


def _rolling_mean(values: pd.Series, matches: pd.DataFrame) -> pd.Series:
    """Average each team's last FORM_WINDOW values within one league season."""
    groups = [matches[key] for key in _TEAM_KEYS]
    rolled = values.groupby(groups).rolling(FORM_WINDOW, min_periods=1).mean()
    return rolled.droplevel(list(range(len(_TEAM_KEYS)))).sort_index()


def compute_training_features(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    """Build the feature matrix and the labels (0 = H, 1 = D, 2 = A), in the input's row order.

    Needs the columns league_code, date, home_team, away_team, fthg, ftag and ftr. An optional
    season column restarts form each season. Odds columns keep their football-data.co.uk names
    and may be missing. Every feature uses only what was known before the match.
    """
    matches = _team_matches(df)
    for stat in _FORM_STATS:
        # shift(1) removes the current match, so its result cannot leak into its own features.
        earlier = matches.groupby(_TEAM_KEYS)[stat].shift(1)
        matches[f"{stat}_before"] = _rolling_mean(earlier, matches).fillna(DEFAULT_FORM[stat])
    matches["rest_days"] = _rest_days(matches, _TEAM_KEYS)

    home = matches[matches["side"] == "home"].sort_values("row")
    away = matches[matches["side"] == "away"].sort_values("row")
    features = pd.DataFrame(
        {
            "home_form_5": home["form_5_before"].to_numpy(),
            "away_form_5": away["form_5_before"].to_numpy(),
            "home_form_5_goals_for": home["goals_for_5_before"].to_numpy(),
            "home_form_5_goals_against": home["goals_against_5_before"].to_numpy(),
            "away_form_5_goals_for": away["goals_for_5_before"].to_numpy(),
            "away_form_5_goals_against": away["goals_against_5_before"].to_numpy(),
            "home_rest_days": home["rest_days"].to_numpy(),
            "away_rest_days": away["rest_days"].to_numpy(),
        },
        index=df.index,
    ).join(_implied_features(df))
    features["home_is_favorite"] = features["implied_home"] > features["implied_away"]
    features["league_code"] = df["league_code"]

    labels = df["ftr"].map({label: index for index, label in enumerate(CLASS_LABELS)})
    return features[list(FEATURE_NAMES)].astype(float), labels.astype(int)


def latest_team_form(df: pd.DataFrame) -> pd.DataFrame:
    """Return one row per team with its form after its most recent match in `df`.

    Unlike the training features, this includes that match, because it describes the team
    going into its next one. `rest_days` is the gap before the most recent match.
    """
    matches = _team_matches(df)
    for stat in _FORM_STATS:
        matches[stat] = _rolling_mean(matches[stat], matches)
    matches["rest_days"] = _rest_days(matches, _TEAM_KEYS).astype(int)
    latest = matches.drop_duplicates("team", keep="last").sort_values("team", ignore_index=True)
    return latest[["team", "league_code", *_FORM_STATS, "rest_days"]]


def compute_inference_features(
    home_team: str,
    away_team: str,
    league_code: int,
    home_form_dict: Mapping[str, Any] | None,
    away_form_dict: Mapping[str, Any] | None,
    odds_implied_probs: Sequence[float] | None,
    kickoff_iso: str,
) -> pd.DataFrame:
    """Build the one-row feature matrix for an upcoming match.

    Form dicts use the keys of DEFAULT_FORM, which also fills in missing ones. Pass
    `odds_implied_probs` as raw `1 / odds` values if possible: their sum gives the bookmaker
    margin, which is recorded as 0 once they have been normalized. The team names and
    the kickoff identify the match but are not features.
    """
    home = {**DEFAULT_FORM, **_known_values(home_form_dict)}
    away = {**DEFAULT_FORM, **_known_values(away_form_dict)}
    implied = normalize_probabilities(odds_implied_probs)
    overround = 0.0
    if implied is None or odds_implied_probs is None:
        # The same stand-in that training uses for a match without odds.
        implied = (1 / 3, 1 / 3, 1 / 3)
    else:
        overround = max(float(sum(odds_implied_probs)) - 1, 0.0)

    values = (
        home["form_5"],
        away["form_5"],
        home["goals_for_5"],
        home["goals_against_5"],
        away["goals_for_5"],
        away["goals_against_5"],
        min(home["rest_days"], MAX_REST_DAYS),
        min(away["rest_days"], MAX_REST_DAYS),
        *implied,
        overround,
        implied[0] > implied[2],
        league_code,
    )
    return pd.DataFrame([[float(value) for value in values]], columns=list(FEATURE_NAMES))


def _known_values(form: Mapping[str, Any] | None) -> dict[str, float]:
    """Keep the usable entries of a form dict as floats."""
    return {
        key: float(value)
        for key, value in (form or {}).items()
        if key in DEFAULT_FORM and value is not None and math.isfinite(value)
    }
