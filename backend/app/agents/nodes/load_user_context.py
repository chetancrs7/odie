"""Load the profile of a signed-in user. No LLM."""

import asyncio
from typing import Any

from app.agents.nodes._base import NodeResult, node
from app.agents.state import OdyxState
from app.db.models import UserProfile
from app.db.session import SessionLocal

# Same values as the column defaults of user_profiles.
DEFAULT_PROFILE: dict[str, Any] = {
    "risk_appetite": "balanced",
    "bankroll_band": None,
    "max_exposure_pct": 0.02,
    "books": [],
    "leagues": [],
    "depth_default": "deep",
}


def _fetch_profile(user_id: str) -> dict[str, Any]:
    """Return the user's profile, or the defaults if there is none yet. Never inserts one."""
    with SessionLocal() as session:
        profile = session.get(UserProfile, user_id)
        if profile is None:
            return {"user_id": user_id, **DEFAULT_PROFILE, "user_exists": False}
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
    if user_id is None:
        return NodeResult({"user_profile": None}, "guest")
    # The database driver blocks, so it runs in a thread.
    profile = await asyncio.to_thread(_fetch_profile, user_id)
    return NodeResult({"user_profile": profile}, "profile loaded")
