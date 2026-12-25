"""Tests for loading the profile from the database."""

from collections.abc import Iterator

import pytest
from sqlalchemy import delete

from app.agents.nodes import load_user_context
from app.agents.state import OdyxState
from app.db.models import UserProfile
from app.db.session import SessionLocal

pytestmark = pytest.mark.db

USER = "test-user-luc-1"
UNKNOWN = "test-user-luc-unknown"


@pytest.fixture
def saved_profile(db_available: None) -> Iterator[None]:
    with SessionLocal() as session:
        session.add(UserProfile(user_id=USER, risk_appetite="aggressive"))
        session.commit()
    yield
    with SessionLocal() as session:
        session.execute(delete(UserProfile).where(UserProfile.user_id.like("test-user-luc-%")))
        session.commit()


async def test_saved_profile(saved_profile: None) -> None:
    profile = (await load_user_context.run(OdyxState(user_id=USER)))["user_profile"]

    assert profile["risk_appetite"] == "aggressive"
    assert profile["user_exists"] is True


async def test_unknown_user_gets_defaults_and_no_row(saved_profile: None) -> None:
    profile = (await load_user_context.run(OdyxState(user_id=UNKNOWN)))["user_profile"]

    assert profile["risk_appetite"] == "balanced"
    assert profile["user_exists"] is False
    with SessionLocal() as session:
        assert session.get(UserProfile, UNKNOWN) is None
