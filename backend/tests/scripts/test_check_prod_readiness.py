"""Tests for the check before a deployment."""

import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from pydantic import SecretStr
from sqlalchemy.exc import OperationalError
from xgboost import DMatrix, train

from app.core.config import BACKEND_DIR, DEFAULT_GUEST_TOKEN_SECRET, Settings
from app.db import session as db_session_module
from app.services.quant_features import CLASS_LABELS, FEATURE_NAMES
from app.services.quant_model import QuantModel
from scripts import check_prod_readiness

ISSUER = "https://tenant.example/"


@pytest.fixture(scope="session")
def model_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Save a tiny model, so that no test needs the trained one."""
    directory = tmp_path_factory.mktemp("model")
    names = list(FEATURE_NAMES)
    data = DMatrix(np.zeros((6, len(names))), label=[0, 1, 2] * 2, feature_names=names)
    booster = train({"objective": "multi:softprob", "num_class": 3}, data, num_boost_round=1)
    metadata = {
        "version": "test",
        "feature_names": names,
        "class_labels": list(CLASS_LABELS),
        "calibration": {"method": "none"},
    }
    QuantModel.from_booster(booster, metadata).save_to_local(str(directory))
    return directory


Use = Callable[..., None]


@pytest.fixture
def use(monkeypatch: pytest.MonkeyPatch, model_dir: Path) -> Use:
    """Return a function that sets the settings: good ones, apart from the given changes."""
    good: dict[str, Any] = {
        "app_env": "production",
        "guest_token_secret": SecretStr("g" * 64),
        "internal_api_token": SecretStr("i" * 64),
        "dev_auth_bypass_user": "",
        "frontend_origins": "https://odie.vercel.app",
        "frontend_origin": "",
        "database_url": SecretStr("postgresql+psycopg://u:p@db.example/odie"),
        "groq_api_key": SecretStr("gsk_" + "1234567890abcdefghij"),
        "oidc_issuer": ISSUER,
        "langfuse_enabled": False,
        "quant_model_local_path": str(model_dir / "quant_v1.json"),
        "quant_model_metadata_local_path": str(model_dir / "quant_v1.meta.json"),
    }

    def use_settings(**changes: Any) -> None:
        defaults = Settings.model_construct()
        settings = defaults.model_copy(update={**good, **changes})
        monkeypatch.setattr(check_prod_readiness, "get_settings", lambda: settings)

    use_settings()
    return use_settings


def run(capsys: pytest.CaptureFixture[str], *options: str) -> tuple[int, dict[str, Any]]:
    """Run the command with --json, and return the exit code and the report by check name."""
    code = check_prod_readiness.main([*options, "--json"])
    report = json.loads(capsys.readouterr().out)
    assert set(report) == {"ok", "checks", "problems", "warnings"}
    assert report["ok"] is (code == 0)
    report["checks"] = {check["name"]: check for check in report["checks"]}
    return code, report


def test_all_good(use: Use, capsys: pytest.CaptureFixture[str]) -> None:
    assert check_prod_readiness.main([]) == 0
    output = capsys.readouterr().out
    assert "RESULT: OK (3 checks passed)" in output
    assert "[OK]   app_env" in output


def test_quiet(use: Use, capsys: pytest.CaptureFixture[str]) -> None:
    assert check_prod_readiness.main(["--quiet"]) == 0
    use(app_env="local")
    assert check_prod_readiness.main(["--quiet"]) == 1
    assert capsys.readouterr().out == "OK\nFAIL\n"


def test_default_run_uses_no_network(
    use: Use, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail(*args: Any, **fields: Any) -> None:
        raise AssertionError("network used")

    monkeypatch.setattr(httpx, "Client", fail)
    monkeypatch.setattr(db_session_module, "SessionLocal", fail)
    code, report = run(capsys)
    assert code == 0
    assert set(report["checks"]) == {"app_env", "prod_config", "quant_model"}


def test_wrong_environment(use: Use, capsys: pytest.CaptureFixture[str]) -> None:
    use(app_env="local")
    code, report = run(capsys)
    assert code == 1
    assert report["checks"]["app_env"]["ok"] is False
    assert report["problems"] == ["APP_ENV is 'local', expected 'production'"]


def test_weak_secret(use: Use, capsys: pytest.CaptureFixture[str]) -> None:
    use(guest_token_secret=SecretStr(DEFAULT_GUEST_TOKEN_SECRET))
    code, report = run(capsys)
    assert code == 1
    assert "GUEST_TOKEN_SECRET" in report["checks"]["prod_config"]["detail"]
    assert DEFAULT_GUEST_TOKEN_SECRET not in json.dumps(report)


def test_failed_table(use: Use, capsys: pytest.CaptureFixture[str]) -> None:
    use(app_env="local")
    assert check_prod_readiness.main([]) == 1
    output = capsys.readouterr().out
    assert "[FAIL] app_env" in output
    assert "RESULT: FAIL (1 of 3 checks failed)" in output


def test_missing_model(use: Use, capsys: pytest.CaptureFixture[str]) -> None:
    use(quant_model_local_path="/nonexistent/file.json")
    code, report = run(capsys)
    assert code == 1
    assert "FileNotFoundError" in report["checks"]["quant_model"]["detail"]


def test_corrupt_model(use: Use, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    path = tmp_path / "quant_v1.json"
    path.write_text('{"not": "a model"', encoding="utf-8")
    use(quant_model_local_path=str(path))
    code, report = run(capsys)
    assert code == 1
    assert "QuantModelError" in report["checks"]["quant_model"]["detail"]


class FakeSession:
    """Answers the counts of the database check, or raises an error."""

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.statement = ""

    def __enter__(self) -> "FakeSession":
        return self

    def __exit__(self, *args: object) -> None:
        pass

    def execute(self, statement: Any) -> "FakeSession":
        if self.error:
            raise self.error
        self.statement = str(statement)
        return self

    def scalar(self) -> int:
        return 42 if "FROM matches" in self.statement else 7


def test_db(use: Use, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(db_session_module, "SessionLocal", FakeSession)
    code, report = run(capsys, "--check-db")
    assert code == 0
    assert report["checks"]["db_reachable"]["detail"] == "matches=42, board_analyses=7"

    error = OperationalError("SELECT 1", {}, Exception("connection refused"))
    monkeypatch.setattr(db_session_module, "SessionLocal", lambda: FakeSession(error))
    code, report = run(capsys, "--check-db")
    assert code == 1
    detail = report["checks"]["db_reachable"]["detail"]
    assert "OperationalError" in detail and "connection refused" in detail


@pytest.mark.parametrize(
    ("status", "document", "problem"),
    [
        (200, {"jwks_uri": "https://x/jwks", "issuer": ISSUER}, None),
        (200, {"jwks_uri": "https://x/jwks"}, None),
        (404, {}, "404"),
        (200, {}, "jwks_uri"),
        (200, ["no", "object"], "jwks_uri"),
        # A missing slash would make every token invalid.
        (200, {"jwks_uri": "https://x/jwks", "issuer": ISSUER.rstrip("/")}, "OIDC_ISSUER"),
        (None, None, "ConnectError"),
    ],
)
def test_oidc(
    use: Use,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    status: int | None,
    document: Any,
    problem: str | None,
) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == f"{ISSUER}.well-known/openid-configuration"
        if status is None:
            raise httpx.ConnectError("refused")
        return httpx.Response(status, json=document)

    client = httpx.Client
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **fields: client(transport=httpx.MockTransport(answer), **fields),
    )
    code, report = run(capsys, "--check-oidc")
    check = report["checks"]["oidc_discovery"]
    assert (code, check["ok"]) == ((1, False) if problem else (0, True))
    assert (problem or "") in check["detail"]


def test_llm_key_format(use: Use, capsys: pytest.CaptureFixture[str]) -> None:
    code, report = run(capsys, "--check-llm")
    assert code == 0
    assert "not verified" in report["checks"]["llm_key_format"]["detail"]

    for key in ("", "replace_me", "gsk_short", "other_1234567890abcdefghij"):
        use(groq_api_key=SecretStr(key))
        code, report = run(capsys, "--check-llm")
        assert (code, report["checks"]["llm_key_format"]["ok"]) == (1, False)


def test_warnings_do_not_fail(use: Use, capsys: pytest.CaptureFixture[str]) -> None:
    use(
        langfuse_enabled=True,
        langfuse_public_key="",
        guardrails_llm_classifier_enabled=True,
        groq_api_key=SecretStr("replace_me"),
    )
    code, report = run(capsys)
    assert code == 0
    assert [word in " ".join(report["warnings"]) for word in ("Langfuse", "classifier")] == [
        True,
        True,
    ]


def test_invalid_settings_are_reported_without_values(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def load() -> Settings:
        return Settings(guest_token_ttl_seconds="my-secret-value")  # type: ignore[arg-type]

    monkeypatch.setattr(check_prod_readiness, "get_settings", load)
    code, report = run(capsys)
    assert code == 1
    assert "GUEST_TOKEN_TTL_SECONDS" in report["checks"]["settings"]["detail"]
    assert "my-secret-value" not in json.dumps(report)


def test_does_not_build_the_api() -> None:
    """app.main raises an error with unsafe settings, which the command has to report."""
    code = "import sys, scripts.check_prod_readiness; sys.exit('app.main' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], cwd=BACKEND_DIR).returncode == 0
