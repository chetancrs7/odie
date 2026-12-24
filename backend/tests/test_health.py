"""Tests for the health and root endpoints."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.main import app

client = TestClient(app)


def test_healthz_returns_ok() -> None:
    response = client.get("/api/v1/healthz")

    assert response.status_code == 200
    # Compare with the active settings so a developer's .env cannot break the test.
    assert response.json() == {"status": "ok", "env": get_settings().app_env}


@pytest.mark.db
def test_readyz_when_database_is_up(db_available: None) -> None:
    response = client.get("/api/v1/readyz")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "db": "ok"}


def test_readyz_when_database_is_down(monkeypatch: pytest.MonkeyPatch) -> None:
    # Nothing listens on port 1, so the connection is refused.
    engine = create_engine(
        "postgresql+psycopg://odie:secret_pw@127.0.0.1:1/odie", connect_args={"connect_timeout": 2}
    )
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: Session(bind=engine))

    response = client.get("/api/v1/readyz")

    assert response.status_code == 503
    # An exact match also proves that no connection details leak into the response.
    assert response.json() == {
        "status": "not_ready",
        "db": "error",
        "detail": "Database connection failed",
    }


def test_root_returns_service_info() -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert response.json() == {"name": "Odie API", "version": app.version, "docs": "/docs"}
