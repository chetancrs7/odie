"""Database engine and session factory."""

from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

# SQLAlchemy 2.x always uses the "future" engine, so the flag is not needed.
engine = create_engine(
    get_settings().database_url.get_secret_value(),
    pool_pre_ping=True,
    # Fail quickly when the server is unreachable, so /readyz does not hang.
    connect_args={"connect_timeout": 5},
)

SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

# Alias for scripts, which use sessions outside FastAPI's dependency injection.
SessionFactory = SessionLocal


def get_db() -> Iterator[Session]:
    """FastAPI dependency that yields a session and always closes it."""
    with SessionLocal() as session:
        yield session
