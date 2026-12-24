"""Tests for finding out who the caller is."""

from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from fastapi import FastAPI, Request

from app.core.auth import CurrentPrincipal, CurrentUser, client_ip
from app.core.config import get_settings
from app.core.errors import install_exception_handlers
from app.core.guest_tokens import issue_guest_token

# The header of an RS256 token. The fake validator does not look at the rest.
OIDC_TOKEN = "eyJhbGciOiJSUzI1NiIsImtpZCI6ImsxIn0.e30.c2ln"


@pytest.fixture
async def mini() -> AsyncIterator[httpx.AsyncClient]:
    app = FastAPI()
    install_exception_handlers(app)

    @app.get("/who")
    def who(principal: CurrentPrincipal) -> dict[str, Any]:
        return {"sub": principal.subject, "type": principal.token_type, "roles": principal.roles}

    @app.get("/users-only")
    def users_only(user: CurrentUser) -> str:
        return user.subject

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def guest_token(ttl_seconds: int = 60) -> str:
    secret = get_settings().guest_token_secret.get_secret_value()
    return issue_guest_token(secret, ttl_seconds, subject_uuid="1")[0]


def use_validator(monkeypatch: pytest.MonkeyPatch, result: dict[str, Any] | Exception) -> None:
    class FakeValidator:
        async def validate(self, token: str) -> dict[str, Any]:
            if isinstance(result, Exception):
                raise result
            return result

    monkeypatch.setattr("app.core.auth.get_validator", FakeValidator)


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer"},
        {"Authorization": "Bearer nonsense"},
        {"Authorization": "Basic dXNlcjpwdw=="},
        bearer(guest_token(ttl_seconds=-60)),
        bearer(guest_token() + "x"),
    ],
    ids=["none", "no token", "malformed", "basic", "expired", "tampered"],
)
async def test_unauthorized(mini: httpx.AsyncClient, headers: dict[str, str]) -> None:
    response = await mini.get("/who", headers=headers)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json()["error"]["code"] == "unauthorized"


async def test_guest(mini: httpx.AsyncClient) -> None:
    headers = {"Authorization": f"bearer {guest_token()}"}

    response = await mini.get("/who", headers=headers)
    assert response.json() == {"sub": "guest:1", "type": "guest", "roles": ["guest"]}

    response = await mini.get("/users-only", headers=headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


@pytest.mark.parametrize(
    ("claims", "roles"),
    [
        ({"realm_access": {"roles": ["user"]}}, ["user"]),
        ({"roles": ["admin", 1]}, ["admin", "1"]),
        ({"realm_access": "x"}, []),
        ({}, []),
    ],
    ids=str,
)
async def test_oidc_user(
    mini: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    claims: dict[str, Any],
    roles: list[str],
) -> None:
    use_validator(monkeypatch, {"sub": "user-1", **claims})

    response = await mini.get("/who", headers=bearer(OIDC_TOKEN))

    assert response.json() == {"sub": "user-1", "type": "oidc", "roles": roles}
    assert (await mini.get("/users-only", headers=bearer(OIDC_TOKEN))).status_code == 200


@pytest.mark.parametrize("result", [ValueError("secret reason"), {}], ids=["invalid", "no sub"])
async def test_invalid_oidc_token_does_not_say_why(
    mini: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch, result: Any
) -> None:
    use_validator(monkeypatch, result)

    response = await mini.get("/who", headers=bearer(OIDC_TOKEN))

    assert response.status_code == 401
    assert response.json()["error"]["message"] == "invalid token"


async def test_dev_bypass_works_only_locally_and_without_a_token(
    mini: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "dev_auth_bypass_user", "devuser")

    assert (await mini.get("/who")).json()["sub"] == "devuser"
    assert (await mini.get("/who", headers=bearer("nonsense"))).status_code == 401

    monkeypatch.setattr(get_settings(), "app_env", "staging")
    assert (await mini.get("/who")).status_code == 401


def test_client_ip() -> None:
    def request(headers: list[tuple[bytes, bytes]], client: tuple[str, int] | None) -> Request:
        return Request({"type": "http", "headers": headers, "client": client})

    forwarded = [(b"x-forwarded-for", b"1.2.3.4, 10.0.0.1")]
    assert client_ip(request(forwarded, ("10.0.0.2", 1))) == "1.2.3.4"
    assert client_ip(request([], ("10.0.0.2", 1))) == "10.0.0.2"
    assert client_ip(request([], None)) == "unknown"
