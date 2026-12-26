"""Tests for the migrations at the start of the API."""

import subprocess
import sys
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import main
from app.core.config import BACKEND_DIR, get_settings


@pytest.fixture
def steps(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Record the steps of the start instead of running them."""
    steps: list[str] = []

    def migrate(command: list[str], **options: Any) -> None:
        assert command == [sys.executable, "-m", "alembic", "upgrade", "head"]
        assert (options["cwd"], options["check"]) == (BACKEND_DIR, True)
        steps.append("migrate")

    monkeypatch.setattr(subprocess, "run", migrate)
    monkeypatch.setattr(main, "init_langfuse", lambda: steps.append("langfuse"))
    return steps


def test_off_by_default(steps: list[str]) -> None:
    assert type(get_settings()).model_fields["auto_migrate_on_startup"].default is False


@pytest.mark.parametrize(
    ("enabled", "expected"), [(False, ["langfuse"]), (True, ["migrate", "langfuse"])]
)
def test_start(
    steps: list[str], monkeypatch: pytest.MonkeyPatch, enabled: bool, expected: list[str]
) -> None:
    monkeypatch.setattr(get_settings(), "auto_migrate_on_startup", enabled)
    with TestClient(main.create_app()):
        assert steps == expected


def test_failed_migration_stops_the_start(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def fail(command: list[str], **options: Any) -> None:
        raise subprocess.CalledProcessError(1, command, output="", stderr="no such revision")

    monkeypatch.setattr(subprocess, "run", fail)
    monkeypatch.setattr(get_settings(), "auto_migrate_on_startup", True)
    with (
        pytest.raises(subprocess.CalledProcessError),
        TestClient(main.create_app()),
    ):
        pass
    assert "no such revision" in caplog.text
