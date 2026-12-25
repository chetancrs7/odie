import logging
from collections.abc import Callable
from typing import Any

import pytest
from pydantic import SecretStr

from app.agents.observability import langfuse_client
from tests.observability.conftest import FakeLangfuse


@pytest.mark.parametrize(
    "changes",
    [
        {"langfuse_enabled": False},
        {"langfuse_public_key": ""},
        {"langfuse_secret_key": SecretStr(" ")},
        {"langfuse_host": ""},
    ],
)
def test_disabled(
    changes: dict[str, Any], configure: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail() -> None:
        raise AssertionError("Langfuse must not be imported")

    monkeypatch.setattr(langfuse_client, "_import_langfuse_class", fail)
    configure(**changes)
    assert not langfuse_client.is_enabled()
    assert langfuse_client.init_langfuse() is None
    assert langfuse_client.get_langfuse() is None
    langfuse_client.shutdown_langfuse()


def test_failed_setup_turns_tracing_off_and_warns_once(
    configure: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def fail() -> None:
        raise ImportError("sk-test is in this message")

    monkeypatch.setattr(langfuse_client, "_import_langfuse_class", fail)
    configure()
    with caplog.at_level(logging.WARNING):
        assert langfuse_client.get_langfuse() is None
        assert langfuse_client.get_langfuse() is None
    assert not langfuse_client.is_enabled()
    assert len(caplog.records) == 1
    assert "sk-test" not in caplog.text


def test_client_is_created_once_with_the_settings(
    fake_langfuse: FakeLangfuse, configure: Callable[..., None]
) -> None:
    assert langfuse_client.init_langfuse() is fake_langfuse
    assert fake_langfuse.options["host"] == "http://langfuse.test"
    assert (fake_langfuse.options["timeout"], fake_langfuse.options["sample_rate"]) == (5, 1.0)


def test_older_sdk_still_gets_the_mask(
    configure: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    class Older:
        def __init__(self, *, public_key: str, secret_key: str, host: str, mask: Any) -> None:
            self.mask = mask

    monkeypatch.setattr(langfuse_client, "_import_langfuse_class", lambda: Older)
    configure()
    assert langfuse_client.get_langfuse().mask is langfuse_client.redact


def test_shutdown_ignores_errors(fake_langfuse: FakeLangfuse) -> None:
    fake_langfuse.broken = True
    langfuse_client.shutdown_langfuse()
    langfuse_client.shutdown_langfuse()
    assert fake_langfuse.shutdowns == 1


def test_redact() -> None:
    data = {"user_id": "u1", "items": [{"user_id": "u1", "n": 1}], "text": "x"}
    assert langfuse_client.redact(data=data) == {
        "user_id": "[redacted]",
        "items": [{"user_id": "[redacted]", "n": 1}],
        "text": "x",
    }
    assert data["user_id"] == "u1"
