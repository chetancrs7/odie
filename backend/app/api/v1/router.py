"""All routes of version 1."""

from fastapi import APIRouter

from app.api.v1 import health
from app.api.v1.routes import (
    analyses,
    analyze,
    auth,
    board,
    feedback,
    internal,
    matches,
    me,
    notifications,
    odds,
    profile,
    watchlist,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(profile.router)
api_router.include_router(me.router)
api_router.include_router(matches.router)
api_router.include_router(odds.router)
api_router.include_router(board.router)
api_router.include_router(analyze.router)
api_router.include_router(feedback.router)
api_router.include_router(analyses.router)
api_router.include_router(watchlist.router)
api_router.include_router(notifications.router)
api_router.include_router(internal.router)
