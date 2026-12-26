"""Scans the source for secrets. Also runs in the `security` job of CI, next to gitleaks."""

import re
import subprocess
from pathlib import Path

import pytest

from app.core.config import DEFAULT_GUEST_TOKEN_SECRET, DEFAULT_INTERNAL_API_TOKEN

REPO_ROOT = Path(__file__).resolve().parents[3]
BACKEND = REPO_ROOT / "backend"
SECRET_PATTERNS = {
    "OpenAI-style key": r"sk-[A-Za-z0-9]{20,}",
    "Groq key": r"gsk_[A-Za-z0-9]{20,}",
    "Stripe live key": r"pk_live_[A-Za-z0-9]{16,}",
    "AWS access key": r"AKIA[0-9A-Z]{16}",
    "private key": r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----",
    "GitHub token": r"ghp_[A-Za-z0-9]{30,}",
    "Slack token": r"xox[baprs]-",
}


def source_files() -> list[Path]:
    files = [
        path
        for folder in ("app", "scripts")
        for path in (BACKEND / folder).rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    ]
    assert len(files) > 50, "the scan did not find the source"
    return files


def find_secrets(text: str) -> list[str]:
    """Return the names of the patterns and the start of each match, not all of it."""
    return [
        f"{name}: {match.group()[:8]}…"
        for name, pattern in SECRET_PATTERNS.items()
        for match in re.finditer(pattern, text)
    ]


def test_source_has_no_secrets() -> None:
    found = [
        f"{path.relative_to(REPO_ROOT)}: {secret}"
        for path in source_files()
        for secret in find_secrets(path.read_text(encoding="utf-8", errors="ignore"))
    ]
    assert not found, "possible secrets in the source:\n" + "\n".join(found)


@pytest.mark.parametrize(
    "text",
    # Put together here, so that no scanner takes this file for a leak.
    [
        "sk-" + "a1" * 12,
        "gsk_" + "a1" * 12,
        "pk_live_" + "a" * 16,
        "AKIA" + "A" * 16,
        "-----BEGIN " + "PRIVATE KEY-----",
        "ghp_" + "a" * 36,
        "xoxb" + "-1",
    ],
)
def test_the_scan_finds_secrets(text: str) -> None:
    assert len(find_secrets(f'KEY = "{text}"')) == 1


def test_default_secrets_are_only_in_the_settings() -> None:
    found = {
        path.relative_to(BACKEND).as_posix()
        for path in source_files()
        for default in (DEFAULT_GUEST_TOKEN_SECRET, DEFAULT_INTERNAL_API_TOKEN)
        if default in path.read_text(encoding="utf-8", errors="ignore")
    }
    assert found == {"app/core/config.py"}, f"default secrets are used in {sorted(found)}"


def test_env_files_are_not_committed() -> None:
    """A local .env is fine, and the README asks for one. It must only stay out of Git."""
    ignored = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert ".env" in ignored, ".gitignore does not list .env"
    try:
        listing = subprocess.run(
            ["git", "ls-files"], cwd=REPO_ROOT, capture_output=True, text=True, check=True
        ).stdout.splitlines()
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a Git checkout")
    committed = [
        path
        for path in listing
        if re.search(r"(^|/)[^/]*\.env(\.[^/]*)?$", path)
        and not path.endswith((".env.example", ".env.production.example"))
    ]
    assert not committed, f"committed environment files: {committed}"
