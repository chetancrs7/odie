"""FastAPI application entrypoint."""

import subprocess
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.agents.observability.langfuse_client import init_langfuse, shutdown_langfuse
from app.api.v1.router import api_router
from app.core.config import BACKEND_DIR, get_settings
from app.core.errors import install_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.core.middleware import RequestContextMiddleware
from app.core.prod_checks import allowed_origins
from app.core.prod_checks import validate_production_settings as _validate_production_settings
from app.core.security_headers import SecurityHeadersMiddleware

logger = get_logger(__name__)

DESCRIPTION = """Explains why football betting odds moved, and whether a bet has value.

Get a token from `POST /api/v1/guest-token`, then send it as `Authorization: Bearer <token>`.
"""

OPENAPI_TAGS = [
    {"name": "auth", "description": "Guest tokens and the current user"},
    {"name": "profile", "description": "Betting preferences of the signed-in user"},
    {"name": "matches", "description": "Matches with their current odds"},
    {"name": "odds", "description": "Odds history"},
    {"name": "board", "description": "The next matches with their latest analysis"},
    {"name": "analyze", "description": "Run an analysis, as JSON or as an event stream"},
    {"name": "analyses", "description": "Saved analyses and share links"},
    {"name": "internal", "description": "For scheduled jobs; needs X-Internal-Token"},
    {"name": "health", "description": "Liveness and readiness"},
]


def _migrate_database() -> None:
    """Apply the database migrations. Raises CalledProcessError if one fails."""
    logger.info("migrating the database")
    try:
        # A process of its own, because Alembic changes the logging setup.
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=BACKEND_DIR,
            check=True,
            capture_output=True,
            text=True,
        )
    except subprocess.CalledProcessError as error:
        logger.error("migration failed: stdout=%s stderr=%s", error.stdout, error.stderr)
        raise
    logger.info("the database is up to date")


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    if get_settings().auto_migrate_on_startup:
        # A failure stops the start: better no API than one on the wrong tables.
        _migrate_database()
    init_langfuse()
    try:
        yield
    finally:
        # Sends the last traces.
        shutdown_langfuse()


def create_app() -> FastAPI:
    """Build the API. Raises RuntimeError if the settings are not safe for production."""
    settings = get_settings()
    configure_logging(settings.log_level)
    if settings.app_env == "production" and (problems := _validate_production_settings(settings)):
        raise RuntimeError(f"Invalid production configuration: {'; '.join(problems)}")

    app = FastAPI(
        title="Odie API",
        version="0.2.0",
        description=DESCRIPTION,
        openapi_tags=OPENAPI_TAGS,
        lifespan=_lifespan,
    )
    app.add_middleware(RequestContextMiddleware)
    # Around the one above, which answers unexpected errors.
    app.add_middleware(SecurityHeadersMiddleware)
    # Added last and so outermost: error responses need the CORS headers as well.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins(settings),
        allow_origin_regex=settings.cors_allow_origin_regex or None,
        # The API uses bearer tokens and no cookies.
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID", "X-Internal-Token"],
        expose_headers=["X-Request-ID", "Retry-After"],
    )
    install_exception_handlers(app)
    app.include_router(api_router)

    @app.get("/", tags=["health"])
    def root() -> dict[str, str]:
        """Identify the service and point to its interactive docs."""
        return {"name": "Odie API", "version": app.version, "docs": "/docs"}

    return app


app = create_app()
