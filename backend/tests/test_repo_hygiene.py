"""Checks of the files that a deployment depends on. test_secret_hygiene.py looks for secrets."""

import re
from pathlib import Path

import pytest
from pydantic_settings import DotEnvSettingsSource

from app.core.config import BACKEND_DIR, REPO_ROOT, Settings
from app.core.prod_checks import validate_production_settings
from app.services.embeddings import MODEL_NAME

TEMPLATE = REPO_ROOT / ".env.production.example"
REAL_SECRETS = {
    "Groq key": r"gsk_[A-Za-z0-9]{20,}",
    "Langfuse secret key": r"sk-lf-[A-Za-z0-9-]{20,}",
    "Langfuse public key": r"pk-lf-[A-Za-z0-9-]{20,}",
    "database password": r"postgresql\+psycopg://[^@\s]+:[^@\s]{12,}@",
    "random hex value": r"\b[0-9a-f]{32,}\b",
}


def lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


def template_values() -> dict[str, str | None]:
    return dict(DotEnvSettingsSource(Settings, env_file=TEMPLATE)._load_env_vars())


def test_gitignore_allows_only_the_quant_model() -> None:
    ignored = lines(REPO_ROOT / ".gitignore")
    positions = [
        ignored.index(line)
        for line in (
            "backend/data/models/*",
            "!backend/data/models/quant_v1.json",
            "!backend/data/models/quant_v1.meta.json",
        )
    ]
    # Later lines win, so the exceptions must come last.
    assert positions == sorted(positions)
    assert not {"backend/data/models/", "/backend/data/models/"} & set(ignored)


def test_template_has_no_real_secrets() -> None:
    text = TEMPLATE.read_text(encoding="utf-8")
    found = [name for name, pattern in REAL_SECRETS.items() if re.search(pattern, text)]
    assert not found, f"possible secrets in {TEMPLATE.name}: {found}"


def test_template_names_exist() -> None:
    unknown = {name for name in template_values() if name.lower() not in Settings.model_fields}
    assert not unknown, f"not in Settings: {unknown}"
    assert not [name for name in template_values() if name.startswith("AWS_")]


def test_template_is_safe_apart_from_its_placeholders(monkeypatch: pytest.MonkeyPatch) -> None:
    """An operator who forgets a secret must not go live with a value that everyone can read."""
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
    settings = Settings(_env_file=TEMPLATE)  # type: ignore[call-arg]
    assert settings.app_env == "production"
    assert settings.auto_migrate_on_startup is True
    assert settings.trusted_proxy_count == 1
    # The quotes around it are not part of the value.
    assert settings.cors_allow_origin_regex == r"https://[a-z0-9-]+\.vercel\.app"
    problems = validate_production_settings(settings)
    assert [problem.split()[0] for problem in problems] == [
        "GUEST_TOKEN_SECRET",
        "INTERNAL_API_TOKEN",
    ]


def test_dockerfile() -> None:
    text = (BACKEND_DIR / "Dockerfile").read_text(encoding="utf-8")
    for part in ("EXPOSE 7860", "USER user", "HEALTHCHECK", "uvicorn", "libgomp1"):
        assert part in text
    # The build must copy what the API needs: the model, the migrations and the MCP server.
    for path in ("data/models/quant_v1.json", "data/models/quant_v1.meta.json", "alembic/"):
        assert re.search(rf"^COPY .*{re.escape(path)}", text, re.MULTILINE), path
    # Otherwise HF_HUB_OFFLINE keeps the API from loading them.
    for model in (MODEL_NAME, Settings.model_fields["rag_rerank_model"].default):
        assert f"'{model}'" in text, f"{model} is not in the image"


@pytest.mark.parametrize("name", [".dockerignore", ".gcloudignore"])
def test_local_files_stay_out_of_the_deployment(name: str) -> None:
    ignored = lines(BACKEND_DIR / name)
    assert {".env", ".env.*", ".venv/", "tests/", "data/football-data/"} <= set(ignored)
    assert not [line for line in ignored if line.startswith("data/models")]
