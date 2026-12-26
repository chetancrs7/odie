"""Check the settings and the quant model before a deployment to production.

Usage: python -m scripts.check_prod_readiness [--check-db] [--check-oidc] [--check-llm]
           [--json | --quiet]

Reads the settings from the environment, like the API. Only --check-db and --check-oidc use the
network. The exit code is 1 if a check fails; warnings do not change it. Secrets are not shown.
"""

import argparse
import json
import logging
import sys
from collections.abc import Callable
from typing import Any

import httpx
from pydantic import ValidationError

# Not app.main: importing it builds the API, which fails with the settings to be checked.
from app.core.config import BACKEND_DIR, Settings, get_settings
from app.core.prod_checks import validate_production_settings
from app.services.quant_model import QuantModel

MISSING_KEYS = ("", "replace_me", "PLACEHOLDER_SET_ME")


class CheckError(Exception):
    """Raised by a check that fails, with the reason."""


def _first_line(error: Exception) -> str:
    return f"{type(error).__name__}: {error}".partition("\n")[0]


def check_app_env(settings: Settings) -> str:
    if settings.app_env != "production":
        raise CheckError(f"APP_ENV is {settings.app_env!r}, expected 'production'")
    return settings.app_env


def check_prod_config(settings: Settings) -> str:
    problems = validate_production_settings(settings)
    if problems:
        raise CheckError("; ".join(problems))
    return "ok"


def check_quant_model(settings: Settings) -> str:
    path = BACKEND_DIR / settings.quant_model_local_path
    if not path.is_file():
        raise CheckError(f"FileNotFoundError: no model at {path}")
    # Given no S3 location, which would hide that the files for the image are broken.
    model = QuantModel(
        model_path=str(path),
        meta_path=str(BACKEND_DIR / settings.quant_model_metadata_local_path),
    )
    model.load()
    if not model.is_loaded():
        raise CheckError("the model did not load")
    return f"{settings.quant_model_local_path} ({path.stat().st_size / 1024:.0f} KB)"


def check_db(settings: Settings) -> str:
    # Imported here, because this creates the engine, which fails with an invalid DATABASE_URL.
    from sqlalchemy import text

    from app.db.session import SessionLocal

    with SessionLocal() as session:
        session.execute(text("SELECT 1"))
        matches = session.execute(text("SELECT count(*) FROM matches")).scalar()
        analyses = session.execute(
            text("SELECT count(*) FROM analyses WHERE user_id = 'system'")
        ).scalar()
    return f"matches={matches}, board_analyses={analyses}"


def check_oidc(settings: Settings) -> str:
    url = f"{settings.oidc_issuer.rstrip('/')}/.well-known/openid-configuration"
    with httpx.Client(timeout=5.0) as client:
        response = client.get(url)
    if response.status_code != 200:
        raise CheckError(f"{url} answered {response.status_code}")
    document = response.json()
    if not isinstance(document, dict) or not document.get("jwks_uri"):
        raise CheckError(f"{url} has no jwks_uri")
    # The API compares this with `iss` in each token, so even a missing slash breaks sign-in.
    issuer = document.get("issuer", settings.oidc_issuer)
    if issuer != settings.oidc_issuer:
        raise CheckError(f"OIDC_ISSUER must be exactly {issuer!r}")
    return "discovery document found"


def check_llm_key(settings: Settings) -> str:
    key = settings.groq_api_key.get_secret_value()
    if not key.startswith("gsk_") or len(key) <= 20:
        raise CheckError("GROQ_API_KEY is missing or does not look like a Groq key (gsk_...)")
    return "key format looks valid (not verified against the API)"


def find_warnings(settings: Settings) -> list[str]:
    warnings = []
    if settings.langfuse_enabled and not (
        settings.langfuse_public_key and settings.langfuse_secret_key.get_secret_value()
    ):
        warnings.append("LANGFUSE_ENABLED is true but a Langfuse key is empty: no traces")
    if (
        settings.guardrails_enabled
        and settings.guardrails_llm_classifier_enabled
        and settings.groq_api_key.get_secret_value() in MISSING_KEYS
    ):
        warnings.append("the LLM classifier is on but GROQ_API_KEY is missing: only patterns check")
    return warnings


def run_check(name: str, check: Callable[[Settings], str], settings: Settings) -> dict[str, Any]:
    try:
        return {"name": name, "ok": True, "detail": check(settings)}
    except CheckError as error:
        return {"name": name, "ok": False, "detail": str(error)}
    except Exception as error:
        return {"name": name, "ok": False, "detail": _first_line(error)}


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    warnings: list[str] = []
    try:
        settings = get_settings()
    except ValidationError as error:
        # Without the values, which can be secrets.
        invalid = [
            f"{'.'.join(map(str, item['loc'])).upper()}: {item['msg']}" for item in error.errors()
        ]
        checks = [{"name": "settings", "ok": False, "detail": "; ".join(invalid)}]
    else:
        selected = [
            ("app_env", check_app_env, True),
            ("prod_config", check_prod_config, True),
            ("quant_model", check_quant_model, True),
            ("db_reachable", check_db, args.check_db),
            ("oidc_discovery", check_oidc, args.check_oidc),
            ("llm_key_format", check_llm_key, args.check_llm),
        ]
        checks = [run_check(name, check, settings) for name, check, wanted in selected if wanted]
        warnings = find_warnings(settings)
    problems = [check["detail"] for check in checks if not check["ok"]]
    return {"ok": not problems, "checks": checks, "problems": problems, "warnings": warnings}


def print_table(report: dict[str, Any]) -> None:
    for check in report["checks"]:
        status = "[OK]" if check["ok"] else "[FAIL]"
        print(f"{status:<6} {check['name']:<15} {check['detail']}")
    print("-----")
    for warning in report["warnings"]:
        print(f"[warn] {warning}")
    failed, total = len(report["problems"]), len(report["checks"])
    if report["ok"]:
        print(f"RESULT: OK ({total} checks passed)")
    else:
        print(f"RESULT: FAIL ({failed} of {total} checks failed)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check an environment before deploying to it.")
    parser.add_argument("--check-db", action="store_true", help="connect to the database")
    parser.add_argument("--check-oidc", action="store_true", help="contact the OIDC provider")
    parser.add_argument(
        "--check-llm", action="store_true", help="check the format of GROQ_API_KEY, without a call"
    )
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true", help="print only JSON")
    output.add_argument("--quiet", action="store_true", help="print only OK or FAIL")
    args = parser.parse_args(argv)
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING)

    report = build_report(args)
    if args.json:
        print(json.dumps(report, indent=2))
    elif args.quiet:
        print("OK" if report["ok"] else "FAIL")
    else:
        print_table(report)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
