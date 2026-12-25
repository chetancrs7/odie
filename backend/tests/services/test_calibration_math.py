"""Tests for the calibration and reliability math."""

from typing import Any

import pytest

from app.api.v1.schemas import SELECTIONS
from app.services.calibration_service import (
    SELECTION_WIN_MAP,
    compute_calibration_buckets,
    selection_won,
    summarize_reliability,
)


def row(estimate: float, outcome: str | None, selection: str = "1x2_home") -> dict[str, Any]:
    return {"estimate": estimate, "selection": selection, "actual_outcome": outcome}


def filled(result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {bucket["bucket"]: bucket for bucket in result["buckets"] if bucket["count"]}


@pytest.mark.parametrize(
    ("selection", "winning", "losing"),
    [
        ("1x2_home", "home", ["draw", "away"]),
        ("1x2_draw", "draw", ["home", "away"]),
        ("1x2_away", "away", ["home", "draw"]),
        ("ou25_over", "over", ["under"]),
        ("ou25_under", "under", ["over"]),
        ("btts_yes", "yes", ["no"]),
        ("btts_no", "no", ["yes"]),
    ],
)
def test_selection_won_all_selections(selection: str, winning: str, losing: list[str]) -> None:
    assert selection_won(selection, winning) is True
    assert [selection_won(selection, outcome) for outcome in losing] == [False] * len(losing)


def test_every_selection_is_mapped() -> None:
    assert set(SELECTION_WIN_MAP) == set(SELECTIONS)


@pytest.mark.parametrize(
    ("selection", "outcome"),
    [("corners", "home"), ("1x2_home", "over"), ("ou25_over", "home"), ("1x2_home", None)],
)
def test_selection_won_unknown_returns_none(selection: str, outcome: str | None) -> None:
    assert selection_won(selection, outcome) is None


def test_calibration_empty_rows() -> None:
    result = compute_calibration_buckets([])

    buckets = result.pop("buckets")
    assert result == {
        "total": 0,
        "settled": 0,
        "pending": 0,
        "unmapped": 0,
        "brier_score": None,
    }
    assert len(buckets) == 10
    for bucket in buckets:
        assert bucket["count"] == 0
        assert bucket["mean_estimate"] is bucket["actual_win_rate"] is bucket["gap"] is None


def test_calibration_pending_and_unmapped() -> None:
    result = compute_calibration_buckets([row(0.5, None), row(0.7, "home"), row(0.6, "over")])

    counts = [result[name] for name in ("total", "settled", "pending", "unmapped")]
    assert counts == [3, 1, 1, 1]
    assert result["brier_score"] == 0.09
    assert list(filled(result)) == ["0.7-0.8"]


def test_calibration_bucket_assignment() -> None:
    result = compute_calibration_buckets([row(value, "home") for value in (0.05, 0.15, 0.95)])

    assert [i for i, bucket in enumerate(result["buckets"]) if bucket["count"]] == [0, 1, 9]
    assert list(filled(result)) == ["0.0-0.1", "0.1-0.2", "0.9-1.0"]


def test_calibration_bucket_boundaries() -> None:
    """A boundary belongs to the upper bucket. 0 and 1 can come from rounding to 3 decimals."""
    for i in range(1, 10):
        result = compute_calibration_buckets([row(i / 10, "home")])
        assert result["buckets"][i]["count"] == 1, i
    result = compute_calibration_buckets([row(0.0, "home"), row(1.0, "home")])
    assert list(filled(result)) == ["0.0-0.1", "0.9-1.0"]


def test_calibration_bucket_math() -> None:
    result = compute_calibration_buckets([row(0.62, "home"), row(0.66, "away")])

    assert filled(result) == {
        "0.6-0.7": {
            "bucket": "0.6-0.7",
            "count": 2,
            "mean_estimate": 0.64,
            "actual_win_rate": 0.5,
            "gap": -0.14,
        }
    }


def test_calibration_brier_score() -> None:
    result = compute_calibration_buckets([row(0.7, "home"), row(0.2, "away")])
    assert result["brier_score"] == 0.065


def test_calibration_rounding() -> None:
    rows = [row(0.611, "home"), row(0.612, "away"), row(0.612, "away")]
    result = compute_calibration_buckets(rows)

    # (0.389**2 + 2 * 0.612**2) / 3 = 0.30014
    assert result["brier_score"] == 0.3001
    bucket = filled(result)["0.6-0.7"]
    assert bucket["mean_estimate"] == 0.6117
    assert bucket["actual_win_rate"] == 0.3333
    assert bucket["gap"] == -0.2783


def test_summarize_reliability_groups_and_sorts() -> None:
    ratings = [("La Liga", True), ("EPL", True), ("EPL", False)]
    rows = [{"key": key, "verdict_right": right} for key, right in ratings]

    assert summarize_reliability(rows) == [
        {
            "key": "EPL",
            "total": 2,
            "verdict_right_true": 1,
            "verdict_right_false": 1,
            "accuracy": 0.5,
        },
        {
            "key": "La Liga",
            "total": 1,
            "verdict_right_true": 1,
            "verdict_right_false": 0,
            "accuracy": 1.0,
        },
    ]


def test_summarize_reliability_empty() -> None:
    assert summarize_reliability([]) == []


def test_summarize_reliability_accuracy_rounding() -> None:
    rows = [{"key": "EPL", "verdict_right": right} for right in (True, False, False)]
    assert summarize_reliability(rows)[0]["accuracy"] == 0.3333
