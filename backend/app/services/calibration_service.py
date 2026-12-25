"""Scores users' own estimates and their ratings of verdicts, and settles estimates.

Calibration compares what a user estimated with what happened: of the selections they gave 70%,
about 70% should win. Reliability is how often the user rated Odie's verdict as right.
"""

from collections import defaultdict
from typing import Any
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.models import Analysis, Feedback, Match, UserEstimate
from app.services.feedback_service import feedback_summary_for_user

# Whether a selection won, per outcome of its market
SELECTION_WIN_MAP: dict[str, dict[str, bool]] = {
    "1x2_home": {"home": True, "draw": False, "away": False},
    "1x2_draw": {"home": False, "draw": True, "away": False},
    "1x2_away": {"home": False, "draw": False, "away": True},
    "ou25_over": {"over": True, "under": False},
    "ou25_under": {"over": False, "under": True},
    "btts_yes": {"yes": True, "no": False},
    "btts_no": {"yes": False, "no": True},
}


# --- Math ---
def selection_won(selection: str, actual_outcome: str | None) -> bool | None:
    """Return None if the outcome is missing or belongs to another market."""
    if actual_outcome is None:
        return None
    return SELECTION_WIN_MAP.get(selection, {}).get(actual_outcome)


def _describe_bucket(label: str, results: list[tuple[float, bool]]) -> dict[str, Any]:
    if not results:
        return {
            "bucket": label,
            "count": 0,
            "mean_estimate": None,
            "actual_win_rate": None,
            "gap": None,
        }
    mean_estimate = sum(estimate for estimate, _ in results) / len(results)
    win_rate = sum(won for _, won in results) / len(results)
    return {
        "bucket": label,
        "count": len(results),
        "mean_estimate": round(mean_estimate, 4),
        "actual_win_rate": round(win_rate, 4),
        "gap": round(win_rate - mean_estimate, 4),
    }


def compute_calibration_buckets(
    rows: list[dict[str, Any]], bucket_count: int = 10
) -> dict[str, Any]:
    """Group settled estimates by size and compare each group with its win rate.

    Rows have `estimate`, `selection` and `actual_outcome`. A positive gap means that the user was
    too careful, a negative one too confident. The Brier score is the mean squared error: 0 is
    perfect, and always saying 50% gives 0.25.
    """
    pending = unmapped = 0
    results: list[tuple[float, bool]] = []
    buckets: list[list[tuple[float, bool]]] = [[] for _ in range(bucket_count)]
    for row in rows:
        if row["actual_outcome"] is None:
            pending += 1
            continue
        won = selection_won(row["selection"], row["actual_outcome"])
        if won is None:
            unmapped += 1
            continue
        estimate = row["estimate"]
        index = min(bucket_count - 1, max(0, int(estimate * bucket_count)))
        buckets[index].append((estimate, won))
        results.append((estimate, won))
    brier_score = None
    if results:
        brier_score = round(sum((est - won) ** 2 for est, won in results) / len(results), 4)
    return {
        "total": len(rows),
        "settled": len(results),
        "pending": pending,
        "unmapped": unmapped,
        "brier_score": brier_score,
        "buckets": [
            _describe_bucket(f"{i / bucket_count:.1f}-{(i + 1) / bucket_count:.1f}", bucket)
            for i, bucket in enumerate(buckets)
        ],
    }


def summarize_reliability(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return the share of verdicts rated as right per `key`, sorted by key."""
    ratings: defaultdict[str, list[bool]] = defaultdict(list)
    for row in rows:
        ratings[row["key"]].append(row["verdict_right"])
    return [
        {
            "key": key,
            "total": len(answers),
            "verdict_right_true": sum(answers),
            "verdict_right_false": len(answers) - sum(answers),
            "accuracy": round(sum(answers) / len(answers), 4),
        }
        for key, answers in sorted(ratings.items())
    ]


# --- Queries ---
def get_user_calibration(db: Session, user_id: str) -> dict[str, Any]:
    """Return the calibration of the user's estimates and the counts of their feedback."""
    rows = db.execute(
        select(UserEstimate.estimate, UserEstimate.actual_outcome, Analysis.market)
        .join(Analysis, UserEstimate.analysis_id == Analysis.id)
        .where(UserEstimate.user_id == user_id)
    )
    estimates = [
        {"estimate": float(estimate), "selection": market, "actual_outcome": outcome}
        for estimate, outcome, market in rows
    ]
    return {
        "user_id": user_id,
        "estimates": compute_calibration_buckets(estimates),
        "feedback": feedback_summary_for_user(db, user_id),
    }


def get_user_reliability(db: Session, user_id: str, group_by: str = "league") -> dict[str, Any]:
    """Return how often the user rated verdicts as right, per league or market."""
    if group_by != "market":
        group_by = "league"
    key = Analysis.market if group_by == "market" else Match.league
    rows = db.execute(
        select(key, Feedback.verdict_right)
        .join(Analysis, Feedback.analysis_id == Analysis.id)
        .join(Match, Analysis.match_id == Match.id)
        .where(Feedback.user_id == user_id, Feedback.verdict_right.is_not(None))
    )
    return {
        "group_by": group_by,
        "groups": summarize_reliability([{"key": name, "verdict_right": ok} for name, ok in rows]),
    }


def settle_estimates(db: Session, settlements: list[dict[str, Any]]) -> dict[str, int]:
    """Save how matches ended, as a list of `analysis_id` and `actual_outcome`.

    Estimates that already have an outcome keep it, so repeating a settlement changes nothing.
    """
    updated = 0
    for settlement in settlements:
        analysis_id: UUID = settlement["analysis_id"]
        settled = db.scalars(
            update(UserEstimate)
            .where(UserEstimate.analysis_id == analysis_id, UserEstimate.actual_outcome.is_(None))
            .values(actual_outcome=settlement["actual_outcome"])
            .returning(UserEstimate.id)
        ).all()
        updated += len(settled)
    db.commit()
    return {"processed": len(settlements), "updated": updated}
