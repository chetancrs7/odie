"""Matches with a summary of their odds."""

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.v1.schemas import MatchDetailOut, MatchListResponse
from app.core.auth import get_current_principal
from app.core.errors import not_found
from app.db.session import get_db
from app.services import catalog

router = APIRouter(tags=["matches"], dependencies=[Depends(get_current_principal)])


@router.get("/matches", response_model=MatchListResponse)
def list_matches(
    db: Annotated[Session, Depends(get_db)],
    league: str | None = None,
    status: str | None = None,
    from_ts: Annotated[datetime | None, Query(alias="from")] = None,
    to_ts: Annotated[datetime | None, Query(alias="to")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    """List matches by kickoff time. Times without a time zone are read as UTC."""
    items, total = catalog.list_matches(
        db, league=league, status=status, from_dt=from_ts, to_dt=to_ts, limit=limit, offset=offset
    )
    return {"items": items, "total": total}


@router.get("/matches/{match_id}", response_model=MatchDetailOut)
def get_match(match_id: UUID, db: Annotated[Session, Depends(get_db)]) -> dict[str, Any]:
    """Return one match with every bookmaker's latest prices."""
    match = catalog.get_match_detail(db, match_id)
    if match is None:
        raise not_found("Match not found")
    return match
