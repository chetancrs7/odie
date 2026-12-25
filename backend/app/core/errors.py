"""Application errors and the JSON envelope that every error response uses.

{"error": {"code": "...", "message": "...", "details": {...} | null}}
"""

import logging
from collections.abc import Sequence
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)

STATUS_CODES = {
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
}


class AppError(Exception):
    """An error that is returned to the client in the envelope."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details
        self.headers = headers or {}


def bad_request(code: str, message: str, details: dict[str, Any] | None = None) -> AppError:
    return AppError(400, code, message, details)


def unauthorized(message: str = "Missing or invalid bearer token") -> AppError:
    return AppError(401, "unauthorized", message, headers={"WWW-Authenticate": "Bearer"})


def forbidden(message: str = "You do not have access to this resource") -> AppError:
    return AppError(403, "forbidden", message)


def not_found(message: str = "Not found", code: str = "not_found") -> AppError:
    return AppError(404, code, message)


def conflict(code: str, message: str, details: dict[str, Any] | None = None) -> AppError:
    return AppError(409, code, message, details)


def rate_limited(retry_after_seconds: int) -> AppError:
    return AppError(
        429,
        "rate_limited",
        f"Rate limit exceeded. Try again in {retry_after_seconds} seconds.",
        {"retry_after_seconds": retry_after_seconds},
        {"Retry-After": str(retry_after_seconds)},
    )


def guardrail_blocked(categories: list[str]) -> AppError:
    return bad_request(
        "guardrail_blocked", "The claim was blocked by the guardrails.", {"categories": categories}
    )


def upstream_error(code: str, message: str) -> AppError:
    return AppError(502, code, message)


def service_unavailable(code: str, message: str) -> AppError:
    return AppError(503, code, message)


def error_response(
    status_code: int,
    code: str,
    message: str,
    details: Any = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Return the envelope as a response."""
    body = {"error": {"code": code, "message": message, "details": details}}
    return JSONResponse(body, status_code=status_code, headers=headers)


def internal_error_response() -> JSONResponse:
    return error_response(500, "internal_error", "Internal server error")


def _compact(errors: Sequence[Any]) -> list[dict[str, Any]]:
    # Leaves out `input`, which would echo the request, and `ctx`, which may not be JSON.
    return [{"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in errors]


def install_exception_handlers(app: FastAPI) -> None:
    """Make every error of the app use the envelope."""

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, error: AppError) -> JSONResponse:
        return error_response(
            error.status_code, error.code, error.message, error.details, error.headers
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, error: RequestValidationError
    ) -> JSONResponse:
        return error_response(422, "validation_error", "Invalid request", _compact(error.errors()))

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(request: Request, error: StarletteHTTPException) -> JSONResponse:
        code = STATUS_CODES.get(error.status_code, "http_error")
        headers = dict(error.headers) if error.headers else None
        return error_response(error.status_code, code, str(error.detail), headers=headers)

    @app.exception_handler(DataError)
    async def handle_data_error(request: Request, error: DataError) -> JSONResponse:
        # Postgres cannot use a value, for example text with a NUL character.
        return error_response(400, "invalid_value", "A value in the request is not supported")

    # RequestContextMiddleware answers errors raised by routes. This one is for errors in
    # the layers around it.
    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, error: Exception) -> JSONResponse:
        logger.error("unhandled error", exc_info=error)
        return internal_error_response()
