"""Tests for the command that refreshes a remote board."""

import json
from typing import Any

import httpx
import pytest

from scripts import refresh_board

ARGS = ["--api-url", "http://x/", "--internal-token", "tok"]


@pytest.fixture
def requests(monkeypatch: pytest.MonkeyPatch) -> list[httpx.Request]:
    """Answer every request with a summary, and collect the requests."""
    requests: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("ingest"):
            return httpx.Response(200, json={"summary": {"written": 2}})
        return httpx.Response(200, json={"matches_found": 3, "errors": ["one"]})

    use_answer(monkeypatch, answer)
    return requests


def use_answer(monkeypatch: pytest.MonkeyPatch, answer: Any) -> None:
    client = httpx.Client

    def new_client(**fields: Any) -> httpx.Client:
        # The default of 5 seconds is much too short for a refresh.
        assert fields["timeout"] == 900
        return client(transport=httpx.MockTransport(answer), **fields)

    monkeypatch.setattr(httpx, "Client", new_client)


def test_skip_ingest(requests: list[httpx.Request], capsys: pytest.CaptureFixture[str]) -> None:
    assert refresh_board.main([*ARGS, "--skip-ingest", "--json"]) == 0

    [request] = requests
    assert str(request.url) == "http://x/api/v1/internal/refresh-board"
    assert request.headers["X-Internal-Token"] == "tok"
    assert json.loads(request.content) == {
        "window_hours": 24,
        "max_matches": 8,
        "force_synthetic": False,
        "skip_ingest": True,
    }
    output = json.loads(capsys.readouterr().out)
    assert output == {"ingest": None, "refresh": {"matches_found": 3, "errors": ["one"]}}


def test_ingest_comes_first(
    requests: list[httpx.Request], capsys: pytest.CaptureFixture[str]
) -> None:
    assert refresh_board.main([*ARGS, "--force-synthetic", "--max-matches", "2"]) == 0

    assert [request.url.path for request in requests] == [
        "/api/v1/internal/ingest",
        "/api/v1/internal/refresh-board",
    ]
    ingest, refresh = (json.loads(request.content) for request in requests)
    assert ingest == {"force_synthetic": True}
    assert (refresh["skip_ingest"], refresh["max_matches"]) == (True, 2)
    assert "matches_found" in capsys.readouterr().out


def test_failures(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    for answer, text in (
        (lambda request: httpx.Response(401, text="bad token"), "401: bad token"),
        (lambda request: httpx.Response(200, text="<html>"), "JSONDecodeError"),
        (refuse, "ConnectError: refused"),
    ):
        use_answer(monkeypatch, answer)
        assert refresh_board.main([*ARGS, "--json"]) == 1
        output = capsys.readouterr()
        assert text in output.err
        assert output.out == ""
        monkeypatch.undo()
