"""Who is calling: a signed-in user, a guest, or the local development user.

Nothing here touches the database.
"""

from dataclasses import dataclass, field
from typing import Annotated, Any

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import jwt
from jose.exceptions import JWTError

from app.core.config import get_settings
from app.core.errors import forbidden, unauthorized
from app.core.guest_tokens import verify_guest_token
from app.core.logging import get_logger
from app.core.oidc import get_validator

logger = get_logger(__name__)


@dataclass(frozen=True)
class Principal:
    """The caller of a request."""

    subject: str
    is_guest: bool
    roles: list[str]
    # oidc | guest | dev | system
    token_type: str
    # Seconds since 1970
    expires_at: int | None = None
    claims: dict[str, Any] = field(default_factory=dict)


def _roles_from_claims(claims: dict[str, Any]) -> list[str]:
    """Return the roles from `roles`, or from where Keycloak puts them."""
    roles = claims.get("roles")
    if not isinstance(roles, list):
        realm_access = claims.get("realm_access")
        roles = realm_access.get("roles") if isinstance(realm_access, dict) else None
    return [str(role) for role in roles] if isinstance(roles, list) else []


# Only gives the docs page its Authorize button. The header is read below, because this class
# would report a missing and a malformed header in the same way.
_bearer_docs = HTTPBearer(auto_error=False, description="A guest token or an OIDC access token")


async def get_current_principal(
    request: Request,
    _credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_docs)] = None,
) -> Principal:
    """Return the caller. Raises a 401 error without a valid token."""
    settings = get_settings()
    authorization = request.headers.get("authorization")
    if not authorization:
        if settings.app_env == "local" and settings.dev_auth_bypass_user:
            return Principal(
                subject=settings.dev_auth_bypass_user,
                is_guest=False,
                roles=["user"],
                token_type="dev",
            )
        raise unauthorized()

    scheme, _, token = authorization.partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not token:
        raise unauthorized()
    try:
        algorithm = jwt.get_unverified_header(token).get("alg")
    except JWTError as error:
        raise unauthorized() from error

    # The algorithm only selects the validator. Each accepts nothing but its own.
    if algorithm == "HS256":
        try:
            claims = verify_guest_token(
                token, settings.guest_token_secret.get_secret_value(), settings.auth_leeway_seconds
            )
        except ValueError as error:
            raise unauthorized(str(error)) from error
        return Principal(
            subject=claims["sub"],
            is_guest=True,
            roles=["guest"],
            token_type="guest",
            expires_at=claims["exp"],
            claims=claims,
        )

    try:
        claims = await get_validator().validate(token)
        subject = str(claims["sub"])
    except Exception as error:
        logger.debug("OIDC token rejected: %s: %s", type(error).__name__, error)
        raise unauthorized("invalid token") from error
    return Principal(
        subject=subject,
        is_guest=False,
        roles=_roles_from_claims(claims),
        token_type="oidc",
        expires_at=claims.get("exp"),
        claims=claims,
    )


CurrentPrincipal = Annotated[Principal, Depends(get_current_principal)]


async def require_user(principal: CurrentPrincipal) -> Principal:
    """Return the caller. Raises a 403 error for guests."""
    if principal.is_guest:
        raise forbidden("This endpoint requires a signed-in user")
    return principal


CurrentUser = Annotated[Principal, Depends(require_user)]


def client_ip(request: Request) -> str:
    """Return the caller's address for rate limits.

    Every proxy adds the address it was called from to the end of X-Forwarded-For. Callers
    can send that header themselves, so only the entries of our own proxies count.
    """
    proxies = get_settings().trusted_proxy_count
    # The header may be sent more than once. The lines belong together, in this order.
    entries = ",".join(request.headers.getlist("x-forwarded-for")).split(",")
    if 0 < proxies <= len(entries) and (address := entries[-proxies].strip()):
        return address
    return request.client.host if request.client else "unknown"
