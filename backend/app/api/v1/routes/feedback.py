"""The signed-in user's feedback on an analysis."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.v1.schemas import FeedbackGetResponse, FeedbackIn, FeedbackOut
from app.core.auth import CurrentUser
from app.db.session import get_db
from app.services import feedback_service

router = APIRouter(prefix="/analyses", tags=["feedback"])

Db = Annotated[Session, Depends(get_db)]


@router.post("/{analysis_id}/feedback", response_model=FeedbackOut)
def post_feedback(
    analysis_id: UUID, payload: FeedbackIn, user: CurrentUser, db: Db
) -> dict[str, Any]:
    """Save feedback. Replaces earlier feedback, also the fields that are left out."""
    return feedback_service.upsert_feedback(db, user.subject, analysis_id, payload)


@router.get("/{analysis_id}/feedback", response_model=FeedbackGetResponse)
def get_feedback(analysis_id: UUID, user: CurrentUser, db: Db) -> dict[str, Any]:
    """Return the user's own feedback, or null."""
    return {"feedback": feedback_service.get_feedback(db, user.subject, analysis_id)}


@router.delete("/{analysis_id}/feedback", status_code=204)
def delete_feedback(analysis_id: UUID, user: CurrentUser, db: Db) -> None:
    """Delete the user's own feedback. Also a 204 if there is none."""
    feedback_service.delete_feedback(db, user.subject, analysis_id)
