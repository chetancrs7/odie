from collections.abc import Callable

import pytest

from scripts import langfuse_smoke
from tests.observability.conftest import FakeLangfuse


def test_disabled(capsys: pytest.CaptureFixture[str]) -> None:
    assert langfuse_smoke.main([]) == 1
    assert "Langfuse disabled" in capsys.readouterr().err


def test_sends_a_trace_and_a_score(
    fake_langfuse: FakeLangfuse, capsys: pytest.CaptureFixture[str]
) -> None:
    assert langfuse_smoke.main([]) == 0
    [score] = fake_langfuse.scores
    assert capsys.readouterr().out == f"Langfuse smoke OK trace_id={score['trace_id']}\n"
    assert fake_langfuse.spans[0].options["trace_context"] == {"trace_id": score["trace_id"]}
    assert fake_langfuse.shutdowns == 1


def test_server_does_not_answer(
    fake_langfuse: FakeLangfuse, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_langfuse.broken = True
    assert langfuse_smoke.main([]) == 1
    assert "no answer from http://langfuse.test: RuntimeError" in capsys.readouterr().err


def test_rejected_keys(
    fake_langfuse: FakeLangfuse,
    configure: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(fake_langfuse, "auth_check", lambda: False)
    assert langfuse_smoke.main([]) == 1
    assert "rejected the keys" in capsys.readouterr().err
    assert fake_langfuse.spans == []
