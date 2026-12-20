"""Tests for the health and root endpoints."""

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app

client = TestClient(app)


def test_healthz_returns_ok() -> None:
    response = client.get("/api/v1/healthz")

    assert response.status_code == 200
    # Compare with the active settings so a developer's .env cannot break the test.
    assert response.json() == {"status": "ok", "env": get_settings().app_env}


def test_root_returns_service_info() -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert response.json() == {"name": "Odie API", "docs": "/docs"}
