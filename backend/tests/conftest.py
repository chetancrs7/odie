"""Shared fixtures for database tests."""

import os
from collections.abc import Iterator

import pytest
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.session import engine


@pytest.fixture(scope="session")
def db_available() -> None:
    """Skip database tests when Postgres is unreachable.

    With RUN_DB_TESTS=1, as in CI, an unreachable database is an error instead.
    """
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        if os.getenv("RUN_DB_TESTS") == "1":
            raise
        pytest.skip("Postgres is not reachable")


@pytest.fixture
def db_session(db_available: None) -> Iterator[Session]:
    """Yield a session whose changes, even committed ones, are undone after the test."""
    with engine.connect() as connection:
        transaction = connection.begin()
        # commit() inside the test only releases a savepoint of the outer transaction.
        with Session(bind=connection, join_transaction_mode="create_savepoint") as session:
            yield session
        transaction.rollback()
