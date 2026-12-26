"""Proves that no endpoint is public by accident.

If a new route fails here, it probably lacks `CurrentPrincipal` or `CurrentUser`. Only add it to
ALLOWED_PUBLIC if everyone may call it, with a comment that says why.
"""

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi import Depends, FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import iter_route_contexts

from app.api.v1.routes.internal import require_internal_token
from app.core.auth import get_current_principal, require_user
from app.main import create_app

ALLOWED_PUBLIC = {
    # Name of the service and its documentation
    "/",
    "/docs",
    "/docs/oauth2-redirect",
    "/redoc",
    "/openapi.json",
    # Health checks of the host
    "/api/v1/healthz",
    "/api/v1/readyz",
    # Where guests get their token; limited per IP address
    "/api/v1/guest-token",
    # Read-only, and the random token in the path is the permission
    "/api/v1/analyses/share/{share_token}",
}
INTERNAL_PREFIX = "/api/v1/internal/"
# Checked by name, so that they cannot disappear or move without notice.
INTERNAL_ROUTES = {
    "/api/v1/internal/ingest",
    "/api/v1/internal/refresh-board",
    "/api/v1/internal/settle-estimates",
}


def dependencies(dependant: Dependant) -> Iterator[Dependant]:
    for dependency in dependant.dependencies:
        yield dependency
        yield from dependencies(dependency)


def classify(app: FastAPI) -> dict[str, list[str]]:
    """Return the routes as `METHOD /path` by kind: public, internal, user or unprotected."""
    kinds: dict[str, list[str]] = {"public": [], "internal": [], "user": [], "unprotected": []}
    # Not app.routes, which hides the routes of included routers.
    for route in iter_route_contexts(app.routes):
        path = route.path or ""
        dependant: Any = getattr(route, "dependant", None)
        found = list(dependencies(dependant)) if dependant else []
        calls: set[Callable[..., Any] | None] = {dependency.call for dependency in found}
        headers = {field.alias for dependency in found for field in dependency.header_params}
        if path in ALLOWED_PUBLIC:
            kind = "public"
        elif path.startswith(INTERNAL_PREFIX):
            protected = require_internal_token in calls and "x-internal-token" in headers
            kind = "internal" if protected else "unprotected"
        else:
            kind = "user" if calls & {get_current_principal, require_user} else "unprotected"
        kinds[kind].append(f"{','.join(sorted(route.methods or []))} {path}")
    return kinds


@pytest.fixture
def app() -> FastAPI:
    return create_app()


def test_every_route_is_protected_or_public_on_purpose(app: FastAPI) -> None:
    kinds = classify(app)
    summary = (
        f"{sum(map(len, kinds.values()))} routes checked: {len(kinds['user'])} authenticated, "
        f"{len(kinds['internal'])} internal-token, {len(kinds['public'])} public"
    )
    print(summary)
    assert not kinds["unprotected"], f"{summary}. Without protection: {kinds['unprotected']}"
    # The documentation lists every route, so this shows that the walk above missed none.
    documented = {path for path in app.openapi()["paths"]}
    checked = {name.split(" ", 1)[1] for names in kinds.values() for name in names}
    assert documented <= checked, f"not checked: {documented - checked}"


def test_lists_name_existing_routes(app: FastAPI) -> None:
    paths = {route.path for route in iter_route_contexts(app.routes)}
    assert paths >= ALLOWED_PUBLIC, f"public but missing: {ALLOWED_PUBLIC - paths}"
    assert {path for path in paths if path and path.startswith(INTERNAL_PREFIX)} == INTERNAL_ROUTES


def test_unprotected_routes_are_found(app: FastAPI) -> None:
    @app.get("/api/v1/open")
    def open_route() -> None: ...

    @app.get("/api/v1/internal/open")
    def open_internal_route() -> None: ...

    @app.get("/api/v1/closed", dependencies=[Depends(require_user)])
    def closed_route() -> None: ...

    kinds = classify(app)
    assert kinds["unprotected"] == ["GET /api/v1/open", "GET /api/v1/internal/open"]
    assert "GET /api/v1/closed" in kinds["user"]
