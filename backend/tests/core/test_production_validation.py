"""Tests for the settings that production refuses to start with."""

import logging
from typing import Any

import pytest
from pydantic import SecretStr

from app.core.config import (
    DEFAULT_GUEST_TOKEN_SECRET,
    DEFAULT_INTERNAL_API_TOKEN,
    Settings,
    get_settings,
)
from app.core.prod_checks import validate_production_settings
from app.main import create_app

VALID: dict[str, Any] = {
    "app_env": "production",
    "guest_token_secret": SecretStr("g" * 32),
    "internal_api_token": SecretStr("i" * 16),
    "dev_auth_bypass_user": None,
    "frontend_origins": "https://odie.vercel.app",
    "frontend_origin": "https://odie.vercel.app",
    "cors_allow_origin_regex": Settings.model_fields["cors_allow_origin_regex"].default,
    "database_url": SecretStr("postgresql+psycopg://u:p@db.example/odie"),
    "guest_token_ttl_seconds": 86400,
    "rate_limit_guest_token_per_hour": 100,
    "guardrails_enabled": True,
    "guardrails_llm_classifier_enabled": True,
    "groq_api_key": SecretStr("a-key"),
    "langfuse_enabled": True,
    "oidc_audience": "odie-web",
}


def validate(**changes: Any) -> list[str]:
    return validate_production_settings(get_settings().model_copy(update={**VALID, **changes}))


def test_valid_settings(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO):
        assert validate() == []
    assert caplog.messages == []


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"guest_token_secret": SecretStr(DEFAULT_GUEST_TOKEN_SECRET)}, "GUEST_TOKEN_SECRET"),
        ({"guest_token_secret": SecretStr("s" * 31)}, "GUEST_TOKEN_SECRET"),
        ({"guest_token_secret": SecretStr("Change-Me" + "s" * 40)}, "GUEST_TOKEN_SECRET"),
        ({"internal_api_token": SecretStr(DEFAULT_INTERNAL_API_TOKEN)}, "INTERNAL_API_TOKEN"),
        ({"internal_api_token": SecretStr("short")}, "INTERNAL_API_TOKEN"),
        ({"dev_auth_bypass_user": "devuser"}, "DEV_AUTH_BYPASS_USER"),
        ({"frontend_origins": "https://odie.vercel.app, *"}, "FRONTEND_ORIGINS"),
        ({"frontend_origin": "*"}, "FRONTEND_ORIGINS"),
        ({"cors_allow_origin_regex": "*"}, "CORS_ALLOW_ORIGIN_REGEX"),
        ({"cors_allow_origin_regex": ".*"}, "CORS_ALLOW_ORIGIN_REGEX"),
        ({"cors_allow_origin_regex": "^.*$"}, "CORS_ALLOW_ORIGIN_REGEX"),
        ({"cors_allow_origin_regex": r"https://.+"}, "CORS_ALLOW_ORIGIN_REGEX"),
        ({"cors_allow_origin_regex": r"https?://[a-z.]*"}, "CORS_ALLOW_ORIGIN_REGEX"),
        ({"database_url": SecretStr("sqlite:///x")}, "DATABASE_URL"),
        ({"guest_token_ttl_seconds": 86401}, "GUEST_TOKEN_TTL_SECONDS"),
        ({"rate_limit_guest_token_per_hour": 101}, "RATE_LIMIT_GUEST_TOKEN_PER_HOUR"),
        ({"guardrails_enabled": False}, "GUARDRAILS_ENABLED"),
    ],
)
def test_unsafe_settings(changes: dict[str, Any], expected: str) -> None:
    [problem] = validate(**changes)
    assert expected in problem
    for value in changes.values():
        if isinstance(value, SecretStr):
            assert value.get_secret_value() not in problem


def test_no_cors_pattern_is_fine() -> None:
    assert validate(cors_allow_origin_regex="") == []


def test_all_problems_are_reported() -> None:
    problems = validate(
        guest_token_secret=SecretStr(""), dev_auth_bypass_user="x", guardrails_enabled=False
    )
    assert len(problems) == 3


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"groq_api_key": SecretStr("replace_me")}, "GROQ_API_KEY"),
        ({"langfuse_enabled": False}, "LANGFUSE_ENABLED"),
        ({"guardrails_llm_classifier_enabled": False}, "GUARDRAILS_LLM_CLASSIFIER_ENABLED"),
        ({"oidc_audience": ""}, "OIDC_AUDIENCE"),
        ({"database_url": Settings.model_fields["database_url"].default}, "DATABASE_URL"),
    ],
)
def test_unwise_settings_are_only_logged(
    changes: dict[str, Any], expected: str, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO):
        assert validate(**changes) == []
    [message] = caplog.messages
    assert expected in message


def test_create_app_checks_only_production(monkeypatch: pytest.MonkeyPatch) -> None:
    # Changes the cached settings instead of the environment, so nothing has to be reloaded.
    settings = get_settings()
    for name, value in {**VALID, "guest_token_secret": SecretStr("short")}.items():
        monkeypatch.setattr(settings, name, value)
    with pytest.raises(
        RuntimeError, match="^Invalid production configuration: GUEST_TOKEN_SECRET must be"
    ):
        create_app()

    monkeypatch.setattr(settings, "app_env", "local")
    assert create_app()

    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "guest_token_secret", VALID["guest_token_secret"])
    assert create_app()
