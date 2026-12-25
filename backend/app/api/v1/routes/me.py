"""How well the signed-in user's estimates and Odie's verdicts turned out."""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.v1.schemas import CalibrationResponse, ReliabilityResponse
from app.core.auth import CurrentUser
from app.db.session import get_db
from app.services import calibration_service

router = APIRouter(prefix="/me", tags=["me"])

Db = Annotated[Session, Depends(get_db)]


@router.get("/calibration", response_model=CalibrationResponse)
def get_calibration(user: CurrentUser, db: Db) -> dict[str, Any]:
    """Compare the user's own estimates with the results, and count their feedback."""
    return calibration_service.get_user_calibration(db, user.subject)


@router.get("/reliability", response_model=ReliabilityResponse)
def get_reliability(
    user: CurrentUser, db: Db, group_by: Literal["league", "market"] = "league"
) -> dict[str, Any]:
    """Return how often the user rated Odie's verdicts as right."""
    return calibration_service.get_user_reliability(db, user.subject, group_by)
