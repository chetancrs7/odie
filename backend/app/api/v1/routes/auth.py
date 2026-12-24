"""Guest tokens, and who the caller is. Users sign in at the OIDC provider, not here."""

from fastapi import APIRouter, Request

from app.api.v1.schemas import GuestTokenResponse, MeResponse
from app.core.auth import CurrentPrincipal, client_ip
from app.core.config import get_settings
from app.core.guest_tokens import issue_guest_token
from app.core.rate_limit import enforce_or_raise

router = APIRouter(tags=["auth"])


@router.post("/guest-token")
def create_guest_token(request: Request) -> GuestTokenResponse:
    """Return a short-lived token for trying the app without an account."""
    settings = get_settings()
    enforce_or_raise(
        f"guest_token:{client_ip(request)}", settings.rate_limit_guest_token_per_hour, 3600
    )
    token, subject = issue_guest_token(
        settings.guest_token_secret.get_secret_value(), settings.guest_token_ttl_seconds
    )
    return GuestTokenResponse(
        access_token=token, expires_in=settings.guest_token_ttl_seconds, subject=subject
    )


@router.get("/me")
def read_me(principal: CurrentPrincipal) -> MeResponse:
    """Describe the caller."""
    return MeResponse(
        subject=principal.subject,
        is_guest=principal.is_guest,
        roles=principal.roles,
        token_type=principal.token_type,
        expires_at=principal.expires_at,
    )
