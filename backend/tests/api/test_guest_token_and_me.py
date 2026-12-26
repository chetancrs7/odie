"""Tests for the whole app that need no database."""

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr

from app.core.config import DEFAULT_GUEST_TOKEN_SECRET, get_settings


async def test_guest_token_works_for_me(client: httpx.AsyncClient) -> None:
    response = await client.post("/api/v1/guest-token")
    token = response.json()

    assert response.status_code == 200
    assert token["token_type"] == "Bearer"
    assert token["expires_in"] == get_settings().guest_token_ttl_seconds

    headers = {"Authorization": f"Bearer {token['access_token']}"}
    me = (await client.get("/api/v1/me", headers=headers)).json()
    assert me["subject"] == token["subject"]
    assert me["is_guest"] is True


async def test_me_without_token(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/me")

    assert response.status_code == 401
    assert response.json() == {
        "error": {
            "code": "unauthorized",
            "message": "Missing or invalid bearer token",
            "details": None,
        }
    }


async def test_guest_tokens_are_limited_per_ip(client: httpx.AsyncClient) -> None:
    codes = [(await client.post("/api/v1/guest-token")).status_code for _ in range(10)]
    denied = await client.post("/api/v1/guest-token")

    assert codes == [200] * 10
    assert denied.status_code == 429
    assert denied.json()["error"]["code"] == "rate_limited"
    assert 3500 < int(denied.headers["retry-after"]) <= 3600


async def test_faked_address_does_not_avoid_the_guest_token_limit(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "trusted_proxy_count", 1)

    async def post(faked: str, real: str) -> int:
        # What the API gets when the proxy adds the real address to the caller's header
        headers = {"X-Forwarded-For": f"{faked}, {real}"}
        return (await client.post("/api/v1/guest-token", headers=headers)).status_code

    codes = [await post(f"6.6.6.{i}", "1.2.3.4") for i in range(11)]

    assert codes == [200] * 10 + [429]
    assert await post("6.6.6.0", "1.2.3.5") == 200


async def test_errors_use_the_envelope(
    client: httpx.AsyncClient, guest_headers: dict[str, str]
) -> None:
    unknown = await client.get("/nope")
    assert (unknown.status_code, unknown.json()["error"]["code"]) == (404, "not_found")

    invalid = await client.post("/api/v1/analyze", json={"match_id": "1"}, headers=guest_headers)
    error = invalid.json()["error"]
    assert (invalid.status_code, error["code"]) == (422, "validation_error")
    assert error["details"][1] == {
        "loc": ["body", "selection"],
        "msg": "Field required",
        "type": "missing",
    }


async def test_unexpected_error_has_envelope_and_cors_headers(
    app: FastAPI, client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*args: object) -> None:
        raise RuntimeError("secret detail")

    monkeypatch.setattr("app.api.v1.routes.auth.issue_guest_token", fail)

    response = await client.post(
        "/api/v1/guest-token", headers={"Origin": "http://localhost:5173", "X-Request-ID": "abc"}
    )

    assert response.status_code == 500
    assert response.json()["error"] == {
        "code": "internal_error",
        "message": "Internal server error",
        "details": None,
    }
    assert response.headers["x-request-id"] == "abc"
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


async def test_request_id_is_created_when_missing_or_unsafe(client: httpx.AsyncClient) -> None:
    for headers in ({}, {"X-Request-ID": "a status=200"}):
        response = await client.get("/", headers=headers)
        assert len(response.headers["x-request-id"]) == 32


@pytest.mark.parametrize(
    ("origin", "allowed"),
    [
        ("http://localhost:5173", True),
        ("https://odie-git-main-me.vercel.app", True),
        ("https://evil.com", False),
        ("https://odie.vercel.app.evil.com", False),
    ],
)
async def test_cors_origins(client: httpx.AsyncClient, origin: str, allowed: bool) -> None:
    response = await client.options(
        "/api/v1/analyze/stream",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )

    assert (response.headers.get("access-control-allow-origin") == origin) is allowed
    assert "access-control-allow-credentials" not in response.headers


def test_docs_list_tags_and_the_stream(app: FastAPI) -> None:
    schema = app.openapi()

    operations = [op for path in schema["paths"].values() for op in path.values()]
    assert all(operation["tags"] for operation in operations)
    stream = schema["paths"]["/api/v1/analyze/stream"]["post"]
    assert "text/event-stream" in stream["responses"]["200"]["content"]


def test_production_refuses_default_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.main import create_app

    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "guest_token_secret", SecretStr(DEFAULT_GUEST_TOKEN_SECRET))
    with pytest.raises(RuntimeError, match="GUEST_TOKEN_SECRET"):
        create_app()

    monkeypatch.setattr(
        settings, "guest_token_secret", SecretStr("a real secret with 32 characters")
    )
    monkeypatch.setattr(settings, "internal_api_token", SecretStr("another long token"))
    assert create_app()
