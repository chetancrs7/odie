"""Short-lived tokens for visitors without an account, signed by the API itself."""

import time
from typing import Any
from uuid import uuid4

from jose import jwt
from jose.exceptions import ExpiredSignatureError, JWTError

GUEST_TOKEN_TYPE = "guest"
SUBJECT_PREFIX = "guest:"
ALGORITHM = "HS256"
ISSUER = "odie-guest"
AUDIENCE = "odie-api"


def issue_guest_token(
    secret: str, ttl_seconds: int, now: int | None = None, subject_uuid: str | None = None
) -> tuple[str, str]:
    """Return a new token and its subject, `guest:<uuid>`."""
    issued_at = int(time.time()) if now is None else now
    subject = f"{SUBJECT_PREFIX}{subject_uuid or uuid4()}"
    payload = {
        "sub": subject,
        "is_guest": True,
        "odie_token_type": GUEST_TOKEN_TYPE,
        "iat": issued_at,
        "exp": issued_at + ttl_seconds,
        "iss": ISSUER,
        "aud": AUDIENCE,
    }
    return jwt.encode(payload, secret, algorithm=ALGORITHM), subject


def verify_guest_token(token: str, secret: str, leeway_seconds: int = 30) -> dict[str, Any]:
    """Return the claims of a guest token. Raises ValueError if it is invalid or expired."""
    try:
        claims: dict[str, Any] = jwt.decode(
            token,
            secret,
            algorithms=[ALGORITHM],
            audience=AUDIENCE,
            issuer=ISSUER,
            options={"leeway": leeway_seconds, "require_exp": True},
        )
    except ExpiredSignatureError as error:
        raise ValueError("expired guest token") from error
    except JWTError as error:
        raise ValueError("invalid guest token") from error

    if (
        claims.get("odie_token_type") != GUEST_TOKEN_TYPE
        or claims.get("is_guest") is not True
        or not str(claims.get("sub", "")).startswith(SUBJECT_PREFIX)
    ):
        raise ValueError("invalid guest token")
    return claims
