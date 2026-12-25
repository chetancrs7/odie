"""The shared Langfuse client.

Langfuse is optional: without it, or if it fails, `get_langfuse()` returns None and Odie works
as usual. The client sends its data from background threads, so nothing waits for the server.
"""

import logging
from typing import Any

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

# State that nodes and tool calls contain, but that Langfuse does not need
PRIVATE_FIELDS = ("user_id",)
REDACTED = "[redacted]"

_CLIENT: Any = None
# Do not try again, and log the same warning, on every analysis.
_FAILED = False


def _import_langfuse_class() -> Any:
    """Import Langfuse only when it is used, because that takes a while."""
    from langfuse import Langfuse

    return Langfuse


def _has_keys(settings: Settings) -> bool:
    return all(
        value.strip()
        for value in (
            settings.langfuse_public_key,
            settings.langfuse_secret_key.get_secret_value(),
            settings.langfuse_host,
        )
    )


def is_enabled() -> bool:
    """Return whether analyses are traced. Says nothing about whether the server answers."""
    settings = get_settings()
    return settings.langfuse_enabled and _has_keys(settings) and not _FAILED


def redact(*, data: Any, **_: Any) -> Any:
    """Remove private fields from everything that is sent. Langfuse calls this."""
    if isinstance(data, dict):
        return {
            key: REDACTED if key in PRIVATE_FIELDS and value else redact(data=value)
            for key, value in data.items()
        }
    if isinstance(data, list | tuple):
        return [redact(data=item) for item in data]
    return data


def _create_client(settings: Settings) -> Any:
    client_class = _import_langfuse_class()
    required = {
        "public_key": settings.langfuse_public_key,
        "secret_key": settings.langfuse_secret_key.get_secret_value(),
        "host": settings.langfuse_host,
        # Required, because without it user IDs would be sent.
        "mask": redact,
    }
    try:
        return client_class(
            **required,
            timeout=settings.langfuse_timeout_seconds,
            debug=settings.langfuse_debug,
            sample_rate=settings.langfuse_sampling_rate,
            environment=settings.app_env,
        )
    except TypeError:
        # Another version of the SDK, which lacks one of the options
        return client_class(**required)


def init_langfuse() -> Any:
    """Create the client if Langfuse is enabled, and return it or None. Can be called again."""
    global _CLIENT, _FAILED
    if _CLIENT is not None or not is_enabled():
        return _CLIENT
    settings = get_settings()
    try:
        _CLIENT = _create_client(settings)
    except Exception as error:
        _FAILED = True
        logger.warning("Langfuse is off, it could not be set up: %s", type(error).__name__)
        logger.debug("Langfuse setup failed", exc_info=True)
        return None
    logger.info("Langfuse is on, host=%s", settings.langfuse_host)
    return _CLIENT


def get_langfuse() -> Any:
    """Return the client, or None if Langfuse is disabled or could not be set up."""
    return init_langfuse() if is_enabled() else None


def shutdown_langfuse() -> None:
    """Send what is left and stop the background threads."""
    global _CLIENT
    client, _CLIENT = _CLIENT, None
    if client is None:
        return
    try:
        # Flushes first
        client.shutdown()
    except Exception:
        logger.debug("Langfuse shutdown failed", exc_info=True)


def reset_langfuse_for_testing() -> None:
    global _CLIENT, _FAILED
    _CLIENT, _FAILED = None, False
