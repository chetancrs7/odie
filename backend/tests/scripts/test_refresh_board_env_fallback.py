"""Tests for the environment variables and the health check of the board refresh command."""

import json
import time
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from scripts import refresh_board

HEALTHZ = "/api/v1/healthz"
INGEST = "/api/v1/internal/ingest"
REFRESH = "/api/v1/internal/refresh-board"
ENV_NAMES = ("ODIE_API_URL", "ODIE_INTERNAL_TOKEN", "ODIE_BOARD_MAX_MATCHES")


class FakeApi:
    """Answers every request and records it. `healthz` holds the next health statuses."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.healthz: Callable[[], int] = lambda: 200

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path == HEALTHZ:
            return httpx.Response(self.healthz(), json={})
        if request.url.path == INGEST:
            return httpx.Response(200, json={"summary": {}})
        return httpx.Response(200, json={"errors": []})

    @property
    def paths(self) -> list[str]:
        return [request.url.path for request in self.requests]


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Replace waiting with a clock that jumps ahead, and return the pauses."""
    pauses: list[float] = []

    def sleep(seconds: float) -> None:
        pauses.append(seconds)

    monkeypatch.setattr(time, "sleep", sleep)
    monkeypatch.setattr(time, "monotonic", lambda: 1000 + sum(pauses))
    return pauses


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch, clock: list[float]) -> FakeApi:
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    fake = FakeApi()
    client = httpx.Client

    def new_client(**fields: Any) -> httpx.Client:
        return client(transport=httpx.MockTransport(fake.answer), **fields)

    monkeypatch.setattr(httpx, "Client", new_client)
    return fake


@pytest.fixture
def env(api: FakeApi, monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    monkeypatch.setenv("ODIE_API_URL", "http://env-url")
    monkeypatch.setenv("ODIE_INTERNAL_TOKEN", "tok-env")
    return monkeypatch


def test_address_and_token_from_env(api: FakeApi, env: pytest.MonkeyPatch) -> None:
    assert refresh_board.main([]) == 0
    assert [str(request.url) for request in api.requests] == [
        f"http://env-url{INGEST}",
        f"http://env-url{REFRESH}",
    ]
    assert {request.headers["X-Internal-Token"] for request in api.requests} == {"tok-env"}


def test_options_win_over_env(api: FakeApi, env: pytest.MonkeyPatch) -> None:
    env.setenv("ODIE_BOARD_MAX_MATCHES", "5")
    options = ["--api-url", "http://option", "--internal-token", "tok-opt", "--max-matches", "2"]
    assert refresh_board.main(options) == 0
    request = api.requests[-1]
    assert request.url.host == "option"
    assert request.headers["X-Internal-Token"] == "tok-opt"
    assert json.loads(request.content)["max_matches"] == 2


@pytest.mark.parametrize(
    ("missing", "option"),
    [("ODIE_API_URL", "--api-url"), ("ODIE_INTERNAL_TOKEN", "--internal-token")],
)
def test_missing_value_exits(
    api: FakeApi, env: pytest.MonkeyPatch, missing: str, option: str
) -> None:
    # An unset GitHub secret arrives as an empty string.
    env.setenv(missing, "")
    with pytest.raises(SystemExit) as exit_info:
        refresh_board.main([])
    # Python prints a text code and exits with 1.
    assert missing in str(exit_info.value.code)
    assert option in str(exit_info.value.code)
    assert api.requests == []


@pytest.mark.parametrize(("value", "expected"), [("5", 5), ("", 8), (None, 8)])
def test_max_matches(
    api: FakeApi, env: pytest.MonkeyPatch, value: str | None, expected: int
) -> None:
    if value is not None:
        env.setenv("ODIE_BOARD_MAX_MATCHES", value)
    assert refresh_board.main([]) == 0
    assert json.loads(api.requests[-1].content)["max_matches"] == expected


def test_max_matches_must_be_a_number(api: FakeApi, env: pytest.MonkeyPatch) -> None:
    env.setenv("ODIE_BOARD_MAX_MATCHES", "many")
    with pytest.raises(SystemExit, match="ODIE_BOARD_MAX_MATCHES must be a number"):
        refresh_board.main([])


def test_no_health_check_by_default(api: FakeApi, env: pytest.MonkeyPatch) -> None:
    assert refresh_board.main([]) == 0
    assert HEALTHZ not in api.paths


def test_wait_healthz_until_ready(
    api: FakeApi,
    env: pytest.MonkeyPatch,
    clock: list[float],
    capsys: pytest.CaptureFixture[str],
) -> None:
    def refuse() -> int:
        raise httpx.ConnectError("refused")

    answers: list[Callable[[], int]] = [lambda: 500, refuse, lambda: 200]
    api.healthz = lambda: answers.pop(0)()
    assert refresh_board.main(["--wait-healthz", "30", "--json"]) == 0
    assert api.paths == [HEALTHZ] * 3 + [INGEST, REFRESH]
    assert clock == [5, 5]
    output = capsys.readouterr()
    assert "healthz ready" in output.err
    # --json still prints only JSON.
    json.loads(output.out)


def test_wait_healthz_timeout(
    api: FakeApi,
    env: pytest.MonkeyPatch,
    clock: list[float],
    capsys: pytest.CaptureFixture[str],
) -> None:
    api.healthz = lambda: 500
    assert refresh_board.main(["--wait-healthz", "12"]) == 1
    assert set(api.paths) == {HEALTHZ}
    assert sum(clock) == 12
    assert "healthz not ready after 12 s: status 500" in capsys.readouterr().err


@pytest.mark.parametrize("option", ["--skip-ingest", "--no-ingest"])
def test_without_ingest(api: FakeApi, env: pytest.MonkeyPatch, option: str) -> None:
    assert refresh_board.main([option]) == 0
    assert api.paths == [REFRESH]


def test_trailing_slash(api: FakeApi, env: pytest.MonkeyPatch) -> None:
    env.setenv("ODIE_API_URL", "http://x/")
    assert refresh_board.main(["--skip-ingest"]) == 0
    assert str(api.requests[0].url) == f"http://x{REFRESH}"
