"""Tests that the production checks moved out of app.main, and that it still uses them."""

import subprocess
import sys

from pydantic import SecretStr

import app.main
from app.core.config import BACKEND_DIR, DEFAULT_GUEST_TOKEN_SECRET, get_settings
from app.core.prod_checks import validate_production_settings


def test_main_uses_the_same_function() -> None:
    assert app.main._validate_production_settings is validate_production_settings


def test_checks_still_work() -> None:
    settings = get_settings().model_copy(
        update={"guest_token_secret": SecretStr(DEFAULT_GUEST_TOKEN_SECRET)}
    )
    problems = validate_production_settings(settings)
    assert any("GUEST_TOKEN_SECRET" in problem for problem in problems)


def test_import_does_not_build_the_api() -> None:
    code = "import sys, app.core.prod_checks; sys.exit('app.main' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], cwd=BACKEND_DIR).returncode == 0
