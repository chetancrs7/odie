"""The odds history of a match."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.v1.schemas import SELECTIONS, MarketGroup, OddsHistoryResponse
from app.core.auth import get_current_principal
from app.core.errors import bad_request, not_found
from app.db.session import get_db
from app.services import catalog

router = APIRouter(tags=["odds"], dependencies=[Depends(get_current_principal)])


@router.get("/matches/{match_id}/odds", response_model=OddsHistoryResponse)
def get_odds_history(
    match_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    market: str | None = None,
    market_group: MarketGroup | None = None,
    bookmaker: str | None = None,
) -> dict[str, Any]:
    """Return a match's odds, oldest first: of one market, of a group, or of all markets."""
    if market and market_group:
        raise bad_request("invalid_query", "provide either market or market_group, not both")
    if market is not None and market not in SELECTIONS:
        raise bad_request(
            "invalid_query", f"unknown market: {market}", {"allowed": list(SELECTIONS)}
        )
    history = catalog.get_odds_history(
        db, match_id, market=market, market_group=market_group, bookmaker=bookmaker
    )
    if history is None:
        raise not_found("Match not found")
    return history
