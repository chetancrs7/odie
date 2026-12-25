"""Routes for scheduled jobs. They need the internal token and accept no user tokens."""

import hmac
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.api.v1.schemas import (
    InternalIngestRequest,
    InternalIngestResponse,
    InternalRefreshBoardRequest,
    InternalRefreshBoardResponse,
    InternalSettleRequest,
    InternalSettleResponse,
)
from app.core.config import get_settings
from app.core.errors import unauthorized, upstream_error
from app.core.logging import get_logger
from app.db.session import SessionLocal, get_db
from app.services import board_refresh, calibration_service
from app.services.odds_ingest import ingest_to_postgres

logger = get_logger(__name__)


def require_internal_token(
    x_internal_token: Annotated[str | None, Header()] = None,
) -> None:
    expected = get_settings().internal_api_token.get_secret_value()
    # Compared as bytes, because compare_digest() raises an error for non-ASCII text. An empty
    # setting must not let requests without a token in.
    if not expected or not hmac.compare_digest(
        (x_internal_token or "").encode(), expected.encode()
    ):
        raise unauthorized("invalid internal token")


router = APIRouter(
    prefix="/internal", tags=["internal"], dependencies=[Depends(require_internal_token)]
)


def _do_ingest(force_synthetic: bool) -> dict[str, Any]:
    with SessionLocal() as session:
        return ingest_to_postgres(session, force_synthetic=force_synthetic)


@router.post("/ingest")
async def ingest(payload: InternalIngestRequest | None = None) -> InternalIngestResponse:
    """Fetch current odds and store them."""
    try:
        summary = await run_in_threadpool(_do_ingest, payload.force_synthetic if payload else False)
    except Exception as error:
        logger.exception("ingestion failed")
        # Without the message, which can contain SQL or connection details.
        raise upstream_error("ingest_failed", type(error).__name__) from error
    return InternalIngestResponse(summary=summary)


@router.post("/refresh-board", response_model=InternalRefreshBoardResponse)
async def refresh_board(payload: InternalRefreshBoardRequest | None = None) -> dict[str, Any]:
    """Fetch odds, analyze the next matches and send watchlist alerts.

    Answers when everything is done, which can take minutes. Single failures are in `errors`.
    """
    return await board_refresh.refresh_board(
        **(payload or InternalRefreshBoardRequest()).model_dump()
    )


@router.post("/settle-estimates", response_model=InternalSettleResponse)
def settle_estimates(
    payload: InternalSettleRequest, db: Annotated[Session, Depends(get_db)]
) -> dict[str, int]:
    """Save the results for users' estimates. Can be repeated: a saved result never changes."""
    return calibration_service.settle_estimates(
        db, [settlement.model_dump() for settlement in payload.settlements]
    )
