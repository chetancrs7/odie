"""Checks of the production settings.

Kept apart from app.main, so that scripts can use them without building the API, which fails
with unsafe settings.
"""

import logging
import re

from app.core.config import DEFAULT_GUEST_TOKEN_SECRET, DEFAULT_INTERNAL_API_TOKEN, Settings

logger = logging.getLogger(__name__)


def validate_production_settings(settings: Settings) -> list[str]:
    """Return what makes the settings unsafe for production, and log what is only unwise.

    Only names settings and never shows their values.
    """
    problems = []
    guest_secret = settings.guest_token_secret.get_secret_value()
    if (
        guest_secret == DEFAULT_GUEST_TOKEN_SECRET
        or "change-me" in guest_secret.lower()
        or len(guest_secret) < 32
    ):
        problems.append(
            "GUEST_TOKEN_SECRET must be a strong random value (>=32 chars, not the default)"
        )
    internal_token = settings.internal_api_token.get_secret_value()
    if internal_token == DEFAULT_INTERNAL_API_TOKEN or len(internal_token) < 16:
        problems.append("INTERNAL_API_TOKEN must be a strong value (>=16 chars, not the default)")
    if settings.dev_auth_bypass_user:
        problems.append("DEV_AUTH_BYPASS_USER must be unset in production")
    if any("*" in origin for origin in allowed_origins(settings)) or _allows_any_origin(
        settings.cors_allow_origin_regex
    ):
        problems.append(
            "FRONTEND_ORIGINS / CORS_ALLOW_ORIGIN_REGEX must not be wildcard in production"
        )
    database_url = settings.database_url.get_secret_value()
    if not database_url.startswith("postgresql"):
        problems.append("DATABASE_URL must be a postgresql URL")
    if settings.guest_token_ttl_seconds > 86400:
        problems.append("GUEST_TOKEN_TTL_SECONDS must be <= 86400 (24h) in production")
    if settings.rate_limit_guest_token_per_hour > 100:
        problems.append("RATE_LIMIT_GUEST_TOKEN_PER_HOUR must be <= 100 in production")
    if not settings.guardrails_enabled:
        problems.append("GUARDRAILS_ENABLED must be true in production")

    if settings.groq_api_key.get_secret_value() in ("", "replace_me", "PLACEHOLDER_SET_ME"):
        logger.warning("GROQ_API_KEY is not set, so analyses will have no LLM output")
    if settings.database_url == Settings.model_fields["database_url"].default:
        logger.warning("DATABASE_URL is the local default")
    if not settings.langfuse_enabled:
        logger.warning("LANGFUSE_ENABLED is false, so analyses are not traced")
    if not settings.guardrails_llm_classifier_enabled:
        logger.info("GUARDRAILS_LLM_CLASSIFIER_ENABLED is false, so only patterns check claims")
    if not settings.oidc_audience:
        logger.warning("OIDC_AUDIENCE is empty, so tokens are matched by client ID only")
    return problems


def _allows_any_origin(pattern: str) -> bool:
    """Return whether a CORS pattern lets in a site that has nothing to do with Odie.

    Tried out instead of compared with a list, because a wildcard can be written in many ways.
    """
    if not pattern:
        return False
    try:
        return any(
            re.fullmatch(pattern, origin)
            for origin in ("https://attacker.example", "http://attacker.example", "https://a.com")
        )
    except re.error:
        # Such as "*", which is no valid pattern
        return True


def allowed_origins(settings: Settings) -> list[str]:
    """Return the browser origins that the API accepts, apart from the CORS pattern."""
    origins = [*settings.frontend_origins.split(","), settings.frontend_origin]
    return list(dict.fromkeys(origin.strip() for origin in origins if origin.strip()))
