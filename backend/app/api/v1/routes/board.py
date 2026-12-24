"""The next matches with their latest analysis."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.v1.schemas import BoardResponse
from app.core.auth import get_current_principal
from app.db.session import get_db
from app.services import catalog

router = APIRouter(tags=["board"], dependencies=[Depends(get_current_principal)])


@router.get("/board", response_model=BoardResponse)
def get_board(
    db: Annotated[Session, Depends(get_db)],
    window_hours: Annotated[int, Query(ge=1, le=168)] = 48,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> dict[str, Any]:
    """Return matches that kick off within the window, or did in the last hour."""
    return {"items": catalog.get_board(db, window_hours=window_hours, limit=limit)}
