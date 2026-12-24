"""Tests for the quant model's feature engineering."""

import math

import pandas as pd
import pytest

from app.services.quant_features import (
    FEATURE_NAMES,
    LEAGUE_CODES,
    compute_inference_features,
    compute_training_features,
    latest_team_form,
    normalize_implied_odds,
)


def make_matches(rows: list[tuple[str, str, str, int, int]], **columns: object) -> pd.DataFrame:
    """Build matches from (date, home, away, home goals, away goals)."""
    df = pd.DataFrame(rows, columns=["date", "home_team", "away_team", "fthg", "ftag"])
    df["date"] = pd.to_datetime(df["date"])
    df["ftr"] = ["H" if h > a else "A" if h < a else "D" for *_, h, a in rows]
    return df.assign(league_code=0, **columns)


# A plays every match at home: win 2-0, draw 1-1, loss 0-3, win 4-1.
MATCHES = [
    ("2024-01-01", "A", "B", 2, 0),
    ("2024-01-08", "A", "C", 1, 1),
    ("2024-01-15", "A", "B", 0, 3),
    ("2024-01-22", "A", "C", 4, 1),
]


def test_feature_order_matches_contract() -> None:
    features, labels = compute_training_features(make_matches(MATCHES))
    assert tuple(features.columns) == FEATURE_NAMES
    assert len(FEATURE_NAMES) == 14
    assert labels.tolist() == [0, 1, 2, 0]


def test_causal_rolling_window() -> None:
    features, _ = compute_training_features(make_matches(MATCHES))
    # Neutral defaults, then the averages of the earlier matches only.
    assert features["home_form_5"].tolist() == pytest.approx([1.5, 3.0, 2.0, 4 / 3])
    assert features["home_form_5_goals_for"].tolist() == pytest.approx([1.4, 2.0, 1.5, 1.0])
    assert features["home_form_5_goals_against"].tolist() == pytest.approx([1.3, 0, 0.5, 4 / 3])
    # B won 3-0 on 15 January, but had only lost before it.
    assert features["away_form_5"].iloc[2] == 0

    changed = [*MATCHES[:2], ("2024-01-15", "A", "B", 9, 0), ("2024-01-22", "A", "C", 0, 9)]
    other, _ = compute_training_features(make_matches(changed))
    pd.testing.assert_frame_equal(features.iloc[:3], other.iloc[:3])


def test_window_covers_five_matches() -> None:
    rows = [(f"2024-01-{day:02}", "A", f"T{day}", 1 if day == 1 else 0, 0) for day in range(1, 8)]
    features, _ = compute_training_features(make_matches(rows))
    # Match 6 still sees the opening win; match 7 does not.
    assert features["home_form_5"].iloc[5] == pytest.approx((3 + 4) / 5)
    assert features["home_form_5"].iloc[6] == pytest.approx(1.0)


def test_row_order_does_not_matter() -> None:
    matches = make_matches(MATCHES)
    features, labels = compute_training_features(matches)
    shuffled, shuffled_labels = compute_training_features(matches.iloc[[2, 0, 3, 1]])
    pd.testing.assert_frame_equal(shuffled.sort_index(), features)
    pd.testing.assert_series_equal(shuffled_labels.sort_index(), labels)


def test_form_restarts_each_season() -> None:
    matches = make_matches(MATCHES, season=["2324", "2324", "2425", "2425"])
    features, _ = compute_training_features(matches)
    assert features["home_form_5"].tolist() == pytest.approx([1.5, 3.0, 1.5, 0.0])
    assert features["home_rest_days"].tolist() == [7, 7, 7, 7]


def test_normalize_implied_odds() -> None:
    probabilities = normalize_implied_odds(1.90, 3.60, 4.20)
    assert sum(probabilities) == pytest.approx(1)
    assert all(0 < probability < 1 for probability in probabilities)
    assert probabilities[0] > probabilities[1] > probabilities[2]


@pytest.mark.parametrize("bad", [None, math.nan, 1.0, 0.0, -2.0])
def test_normalize_implied_odds_missing(bad: float | None) -> None:
    assert normalize_implied_odds(bad, 3.60, 4.20) == (1 / 3, 1 / 3, 1 / 3)


def test_odds_fall_back_to_the_next_source() -> None:
    matches = make_matches(
        MATCHES,
        AvgH=[2.0, None, None, None],
        AvgD=[4.0, 4.0, None, None],
        AvgA=[4.0, 4.0, None, None],
        PSH=[9.0, 4.0, None, None],
        PSD=[9.0, 4.0, None, None],
        PSA=[9.0, 2.0, None, None],
        B365H=[9.0, 9.0, 3.0, None],
        B365D=[9.0, 9.0, 3.0, None],
        B365A=[9.0, 9.0, 2.0, None],
    )
    features, _ = compute_training_features(matches)
    # Average, then Pinnacle, then Bet365, then nothing at all.
    assert features["implied_home"].tolist() == pytest.approx([0.5, 0.25, 2 / 7, 1 / 3])
    assert features["implied_overround"].tolist() == pytest.approx([0, 0, 1 / 6, 0])
    assert features["home_is_favorite"].tolist() == [1, 0, 0, 0]


def test_rest_days_capped() -> None:
    rows = [("2024-01-01", "A", "B", 1, 0), ("2024-01-31", "A", "C", 1, 0)]
    features, _ = compute_training_features(make_matches(rows))
    assert features["home_rest_days"].tolist() == [7, 14]
    assert features["away_rest_days"].tolist() == [7, 7]


def test_inference_features_match_training_columns() -> None:
    frame = compute_inference_features(
        "A", "B", 0, {"form_5": 2.0}, None, (0.55, 0.30, 0.20), "2025-01-01T15:00:00Z"
    )
    assert tuple(frame.columns) == FEATURE_NAMES
    assert len(frame) == 1
    row = frame.iloc[0]
    assert row["home_form_5"] == 2.0
    assert row["away_form_5"] == 1.5
    assert row[["implied_home", "implied_draw", "implied_away"]].sum() == pytest.approx(1)
    assert row["implied_overround"] == pytest.approx(0.05)


def test_inference_reproduces_training_features() -> None:
    """The same match must give the same features on both paths."""
    odds = {"AvgH": 1.9, "AvgD": 3.6, "AvgA": 4.2}
    matches = make_matches(MATCHES, **odds)
    features, _ = compute_training_features(matches)
    form = latest_team_form(matches.iloc[:3]).set_index("team")

    def form_of(team: str, rest_days: int) -> dict[str, float]:
        return {**form.loc[team].to_dict(), "rest_days": rest_days}

    implied = tuple(1 / price for price in odds.values())
    frame = compute_inference_features(
        "A", "C", 0, form_of("A", 7), form_of("C", 14), implied, "2024-01-22T15:00:00Z"
    )
    assert frame.iloc[0].tolist() == pytest.approx(features.iloc[3].tolist())


def test_latest_team_form_includes_the_last_match() -> None:
    form = latest_team_form(make_matches(MATCHES)).set_index("team")
    assert sorted(form.index) == ["A", "B", "C"]
    assert form.loc["A", "form_5"] == pytest.approx(7 / 4)
    assert form.loc["B", "goals_for_5"] == pytest.approx(1.5)
    assert form.loc["B", "rest_days"] == 14


def test_league_code_mapping() -> None:
    assert LEAGUE_CODES == {
        "EPL": 0,
        "La Liga": 1,
        "Serie A": 2,
        "Bundesliga": 3,
        "Ligue 1": 4,
    }
