"""Liveness and readiness endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings

router = APIRouter(tags=["health"])


@router.get("/healthz")
def healthz(settings: Annotated[Settings, Depends(get_settings)]) -> dict[str, str]:
    """Report that the process is up and which environment it runs in."""
    return {"status": "ok", "env": settings.app_env}


@router.get("/readyz")
def readyz() -> dict[str, str]:
    """Report that the API can accept traffic. Does not check dependencies yet."""
    return {"status": "ready"}
