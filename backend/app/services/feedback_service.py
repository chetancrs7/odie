"""Reads and writes users' feedback on analyses, and counts it.

Users can rate their own analyses and the public ones. Someone else's analysis is treated like one
that does not exist, so that the answers do not reveal it.
"""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.agents.observability.tracing import score_analysis
from app.api.v1.schemas import FeedbackIn
from app.core.errors import not_found
from app.db.models import Analysis, Feedback
from app.services.watchlist_service import SYSTEM_SUBJECT


def iso(moment: datetime | None) -> str | None:
    return None if moment is None else moment.astimezone(UTC).isoformat()


def feedback_to_dict(row: Feedback) -> dict[str, Any]:
    return {
        "id": row.id,
        "analysis_id": str(row.analysis_id),
        "user_id": row.user_id,
        "useful": row.useful,
        "verdict_right": row.verdict_right,
        "note": row.note,
        "created_at_iso": iso(row.created_at),
    }


def can_access_analysis(analysis: Analysis, user_id: str) -> bool:
    """Whether it is the user's own, from the board refresh, or sample data without an owner."""
    return analysis.user_id is None or analysis.user_id in (user_id, SYSTEM_SUBJECT)


def _require_access(db: Session, user_id: str, analysis_id: UUID) -> None:
    analysis = db.get(Analysis, analysis_id)
    if analysis is None or not can_access_analysis(analysis, user_id):
        raise not_found("analysis not found")


def _normalized_note(payload: FeedbackIn) -> str | None:
    return (payload.note or "").strip() or None


def _emit_langfuse_scores(user_id: str, analysis_id: UUID, payload: FeedbackIn) -> None:
    """Add the answers to the analysis's trace. Changed answers replace the earlier scores.

    Never raises and does not wait: the scores are sent in the background.
    """
    for name in ("useful", "verdict_right"):
        answer = getattr(payload, name)
        value = None if answer is None else float(answer)
        score_analysis(str(analysis_id), name, value, source=user_id)


def upsert_feedback(
    db: Session, user_id: str, analysis_id: UUID, payload: FeedbackIn
) -> dict[str, Any]:
    """Save the user's feedback and return it. Raises a 404 error without access.

    Replaces earlier feedback completely, except for its ID and creation time.
    """
    _require_access(db, user_id, analysis_id)
    values = {
        "useful": payload.useful,
        "verdict_right": payload.verdict_right,
        "note": _normalized_note(payload),
    }
    row = db.scalars(
        insert(Feedback)
        .values(analysis_id=analysis_id, user_id=user_id, **values)
        .on_conflict_do_update(
            # Must match the partial index uq_feedback_analysis_user.
            index_elements=[Feedback.analysis_id, Feedback.user_id],
            index_where=text("user_id IS NOT NULL"),
            set_=values,
        )
        .returning(Feedback),
        execution_options={"populate_existing": True},
    ).one()
    db.commit()
    _emit_langfuse_scores(user_id, analysis_id, payload)
    return feedback_to_dict(row)


def get_feedback(db: Session, user_id: str, analysis_id: UUID) -> dict[str, Any] | None:
    """Return the user's feedback, or None. Raises a 404 error without access."""
    _require_access(db, user_id, analysis_id)
    row = db.scalars(
        select(Feedback).filter_by(analysis_id=analysis_id, user_id=user_id)
    ).one_or_none()
    return None if row is None else feedback_to_dict(row)


def delete_feedback(db: Session, user_id: str, analysis_id: UUID) -> None:
    """Delete the user's feedback, if there is any. Raises a 404 error without access."""
    _require_access(db, user_id, analysis_id)
    db.execute(
        delete(Feedback).where(Feedback.analysis_id == analysis_id, Feedback.user_id == user_id)
    )
    db.commit()


def feedback_summary_for_user(db: Session, user_id: str) -> dict[str, int]:
    """Count the user's answers. Unanswered questions only count in `total`."""
    row = db.execute(
        select(
            func.count().label("total"),
            func.count().filter(Feedback.useful.is_(True)).label("useful_true"),
            func.count().filter(Feedback.useful.is_(False)).label("useful_false"),
            func.count().filter(Feedback.verdict_right.is_(True)).label("verdict_right_true"),
            func.count().filter(Feedback.verdict_right.is_(False)).label("verdict_right_false"),
        ).where(Feedback.user_id == user_id)
    ).one()
    return dict(row._mapping)
