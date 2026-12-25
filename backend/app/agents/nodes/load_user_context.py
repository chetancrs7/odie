"""Load the profile of a signed-in user. No LLM."""

import asyncio
from typing import Any

from app.agents.nodes._base import NodeResult, node
from app.agents.state import OdyxState
from app.api.v1.schemas import UserProfileIn
from app.core.guest_tokens import SUBJECT_PREFIX
from app.db.models import UserProfile
from app.db.session import SessionLocal


def _fetch_profile(user_id: str) -> dict[str, Any] | None:
    """Return the user's saved profile, or None."""
    with SessionLocal() as session:
        profile = session.get(UserProfile, user_id)
        if profile is None:
            return None
        return {
            "user_id": user_id,
            "risk_appetite": profile.risk_appetite,
            "bankroll_band": profile.bankroll_band,
            "max_exposure_pct": float(profile.max_exposure_pct),
            "books": list(profile.books),
            "leagues": list(profile.leagues),
            "depth_default": profile.depth_default,
            "user_exists": True,
        }


@node("load_user_context", fallback={"user_profile": None})
async def run(state: OdyxState) -> NodeResult:
    user_id = state.get("user_id")
    if not user_id or user_id.startswith(SUBJECT_PREFIX):
        # Guests cannot save a profile, so there is nothing to look up.
        return NodeResult({"user_profile": None}, "guest")
    # The database driver blocks, so it runs in a thread.
    profile = await asyncio.to_thread(_fetch_profile, user_id)
    if profile is None:
        defaults = {"user_id": user_id, **UserProfileIn().model_dump(), "user_exists": False}
        return NodeResult({"user_profile": defaults}, "no profile (defaults)")
    return NodeResult({"user_profile": profile}, "profile loaded")
