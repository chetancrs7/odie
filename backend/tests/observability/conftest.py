"""Fixtures for the observability tests. No test sends anything to a server."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import pytest

from app.agents.observability import langfuse_client
from app.agents.observability.langfuse_client import reset_langfuse_for_testing
from app.core.config import get_settings


class FakeSpan:
    def __init__(self, options: dict[str, Any]) -> None:
        self.options = options
        self.updates: list[dict[str, Any]] = []
        self.error: BaseException | None = None
        self.closed = False

    def update(self, **fields: Any) -> None:
        self.updates.append(fields)


class FakeLangfuse:
    """Records what the app does with the client. `broken` makes every method fail."""

    broken = False

    def __init__(self, **options: Any) -> None:
        self.options = options
        self.spans: list[FakeSpan] = []
        self.scores: list[dict[str, Any]] = []
        self.shutdowns = 0

    def _check(self) -> None:
        if self.broken:
            raise RuntimeError("Langfuse is broken")

    @contextmanager
    def start_as_current_observation(self, **options: Any) -> Iterator[FakeSpan]:
        self._check()
        span = FakeSpan(options)
        self.spans.append(span)
        try:
            yield span
        except BaseException as error:
            span.error = error
            raise
        finally:
            span.closed = True

    def create_score(self, **fields: Any) -> None:
        self._check()
        self.scores.append(fields)

    def auth_check(self) -> bool:
        self._check()
        return True

    def shutdown(self) -> None:
        self.shutdowns += 1
        self._check()


@pytest.fixture(autouse=True)
def reset_client() -> Iterator[None]:
    reset_langfuse_for_testing()
    yield
    reset_langfuse_for_testing()


@pytest.fixture
def configure(monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    """Set Langfuse settings, by default valid ones."""

    def set_values(**changes: Any) -> None:
        from pydantic import SecretStr

        settings = get_settings()
        values = {
            "langfuse_enabled": True,
            "langfuse_public_key": "pk-test",
            "langfuse_secret_key": SecretStr("sk-test"),
            "langfuse_host": "http://langfuse.test",
            **changes,
        }
        for name, value in values.items():
            monkeypatch.setattr(settings, name, value)

    return set_values


@pytest.fixture
def fake_langfuse(
    configure: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> Iterator[FakeLangfuse]:
    """Turn tracing on with a fake client."""
    configure()
    monkeypatch.setattr(langfuse_client, "_import_langfuse_class", lambda: FakeLangfuse)
    client = langfuse_client.get_langfuse()
    assert isinstance(client, FakeLangfuse)
    yield client
