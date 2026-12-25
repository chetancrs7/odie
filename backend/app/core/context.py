"""IDs of the current request and analysis, for the logs.

Context variables belong to one asyncio task and are copied into the tasks and threads that it
starts, so concurrent requests do not mix.
"""

from contextvars import ContextVar, Token

_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)
_analysis_id: ContextVar[str | None] = ContextVar("analysis_id", default=None)


def _reset(variable: ContextVar[str | None], token: Token[str | None]) -> None:
    try:
        variable.reset(token)
    except ValueError:
        # The token is from another context, for example if a cancelled stream is cleaned up in
        # another task. That context ends anyway.
        pass


def set_request_id(value: str | None) -> Token[str | None]:
    return _request_id.set(value)


def reset_request_id(token: Token[str | None]) -> None:
    _reset(_request_id, token)


def get_request_id() -> str | None:
    return _request_id.get()


def set_analysis_id(value: str | None) -> Token[str | None]:
    return _analysis_id.set(value)


def reset_analysis_id(token: Token[str | None]) -> None:
    _reset(_analysis_id, token)


def get_analysis_id() -> str | None:
    return _analysis_id.get()


def reset_context() -> None:
    """Forget both IDs."""
    _request_id.set(None)
    _analysis_id.set(None)
