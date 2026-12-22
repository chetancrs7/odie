"""Liveness and readiness endpoints."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db

logger = logging.getLogger(__name__)

router = APIRouter(tags=["health"])


@router.get("/healthz")
def healthz(settings: Annotated[Settings, Depends(get_settings)]) -> dict[str, str]:
    """Report that the process is up and which environment it runs in."""
    return {"status": "ok", "env": settings.app_env}


@router.get(
    "/readyz",
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"description": "Database unreachable"}},
)
def readyz(session: Annotated[Session, Depends(get_db)]) -> JSONResponse:
    """Report whether the API can reach its database."""
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError as error:
        # Driver messages can contain the host and user, so never return or log them.
        logger.warning("Readiness check failed: %s", type(error).__name__)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "status": "not_ready",
                "db": "error",
                "detail": "Database connection failed",
            },
        )
    return JSONResponse(content={"status": "ready", "db": "ok"})
