"""FastAPI application entrypoint."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.agents.observability.langfuse_client import init_langfuse, shutdown_langfuse
from app.api.v1.router import api_router
from app.core.config import (
    DEFAULT_GUEST_TOKEN_SECRET,
    DEFAULT_INTERNAL_API_TOKEN,
    Settings,
    get_settings,
)
from app.core.errors import install_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.core.middleware import RequestContextMiddleware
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


def _validate_production_settings(settings: Settings) -> None:
    """Raise RuntimeError if production runs with secrets that anyone can read in the repo."""
    problems = []
    if settings.guest_token_secret.get_secret_value() in ("", DEFAULT_GUEST_TOKEN_SECRET):
        problems.append("GUEST_TOKEN_SECRET is not set to a secret value")
    if settings.internal_api_token.get_secret_value() in ("", DEFAULT_INTERNAL_API_TOKEN):
        problems.append("INTERNAL_API_TOKEN is not set to a secret value")
    if settings.app_env == "production" and problems:
        raise RuntimeError(f"Refusing to start with APP_ENV=production: {'; '.join(problems)}")
    if settings.app_env != "local":
        if settings.groq_api_key.get_secret_value() in ("", "replace_me"):
            problems.append("GROQ_API_KEY is not set, so analyses will have no LLM output")
        default_url = Settings.model_fields["database_url"].default
        if settings.database_url == default_url:
            problems.append("DATABASE_URL is the local default")
        for problem in problems:
            logger.warning("configuration: %s", problem)


def _allowed_origins(settings: Settings) -> list[str]:
    origins = [*settings.frontend_origins.split(","), settings.frontend_origin]
    return list(dict.fromkeys(origin.strip() for origin in origins if origin.strip()))


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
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
    _validate_production_settings(settings)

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
        allow_origins=_allowed_origins(settings),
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
