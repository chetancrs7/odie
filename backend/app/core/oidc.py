"""Validation of access tokens from the OIDC provider (Keycloak locally).

Any provider with a discovery document and RS256 keys works, so a hosted one only needs
other OIDC_* settings.
"""

import time
from typing import Any

import httpx
from jose import jwk, jwt

from app.core.config import get_settings

ALGORITHM = "RS256"
# Without this pause, tokens with made-up key IDs would cause a request to the provider each.
FORCED_REFRESH_PAUSE_SECONDS = 10


async def _http_get_json(url: str, timeout: float = 5.0) -> dict[str, Any]:
    """Fetch a JSON document. Replaced in tests."""
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.get(url)
        response.raise_for_status()
        document: dict[str, Any] = response.json()
        return document


class OIDCValidator:
    """Checks tokens against the provider's public keys, which it caches."""

    def __init__(
        self,
        issuer: str,
        audience: str | None,
        client_id: str | None,
        leeway_seconds: int,
        jwks_cache_ttl_seconds: int,
    ) -> None:
        self.issuer = issuer
        self.audience = audience
        self.client_id = client_id
        self.leeway_seconds = leeway_seconds
        self.jwks_cache_ttl_seconds = jwks_cache_ttl_seconds
        self._discovery: dict[str, Any] | None = None
        self._jwks: dict[str, Any] | None = None
        self._jwks_fetched_at = 0.0
        self._forced_refresh_at: float | None = None

    async def _get_discovery(self) -> dict[str, Any]:
        if self._discovery is None:
            base = self.issuer.rstrip("/")
            self._discovery = await _http_get_json(f"{base}/.well-known/openid-configuration")
        return self._discovery

    async def _get_jwks(self, force: bool = False) -> dict[str, Any]:
        age = time.monotonic() - self._jwks_fetched_at
        if self._jwks is None or force or age > self.jwks_cache_ttl_seconds:
            discovery = await self._get_discovery()
            self._jwks = await _http_get_json(discovery["jwks_uri"])
            self._jwks_fetched_at = time.monotonic()
        return self._jwks

    @staticmethod
    def _find_key(jwks: dict[str, Any], kid: str | None) -> dict[str, Any] | None:
        keys: list[dict[str, Any]] = jwks.get("keys", [])
        if kid is None:
            return keys[0] if len(keys) == 1 else None
        return next((key for key in keys if key.get("kid") == kid), None)

    async def _signing_key(self, kid: str | None) -> dict[str, Any]:
        key = self._find_key(await self._get_jwks(), kid)
        if key is None and self._may_force_refresh():
            # The provider may have changed its keys since they were cached.
            self._forced_refresh_at = time.monotonic()
            key = self._find_key(await self._get_jwks(force=True), kid)
        if key is None:
            raise ValueError("unknown signing key")
        return key

    def _may_force_refresh(self) -> bool:
        last = self._forced_refresh_at
        return last is None or time.monotonic() - last >= FORCED_REFRESH_PAUSE_SECONDS

    def _is_for_this_api(self, claims: dict[str, Any]) -> bool:
        audience = claims.get("aud")
        audiences = audience if isinstance(audience, list) else [audience]
        if self.audience and self.audience in audiences:
            return True
        # Keycloak names the client in `azp`, and by default not in `aud`.
        return bool(self.client_id) and (
            claims.get("azp") == self.client_id or self.client_id in audiences
        )

    async def validate(self, token: str) -> dict[str, Any]:
        """Return the claims of a valid token, and raise an exception for any other."""
        header = jwt.get_unverified_header(token)
        if header.get("alg") != ALGORITHM:
            raise ValueError("wrong alg for OIDC token")
        entry = await self._signing_key(header.get("kid"))
        claims: dict[str, Any] = jwt.decode(
            token,
            # Given explicitly, because a JWKS entry does not have to name its algorithm.
            jwk.construct(entry, algorithm=ALGORITHM),
            algorithms=[ALGORITHM],
            issuer=self.issuer,
            # The audience is checked below, because python-jose knows nothing about `azp`.
            options={"verify_aud": False, "leeway": self.leeway_seconds, "require_exp": True},
        )
        if not self._is_for_this_api(claims):
            raise ValueError("invalid audience")
        return claims


_validator: OIDCValidator | None = None


def get_validator() -> OIDCValidator:
    """Return the shared validator, which keeps the key cache."""
    global _validator
    if _validator is None:
        settings = get_settings()
        _validator = OIDCValidator(
            issuer=settings.oidc_issuer,
            audience=settings.oidc_audience,
            client_id=settings.oidc_client_id,
            leeway_seconds=settings.auth_leeway_seconds,
            jwks_cache_ttl_seconds=settings.auth_jwks_cache_ttl_seconds,
        )
    return _validator


def reset_validator() -> None:
    """Forget the shared validator, for tests."""
    global _validator
    _validator = None
