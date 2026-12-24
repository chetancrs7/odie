"""Tests for the validation of OIDC tokens, with own keys and without network."""

import base64
import time
from typing import Any

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jose import jwt
from jose.exceptions import JWTError

from app.core import oidc
from app.core.oidc import OIDCValidator

ISSUER = "https://issuer.test/realms/odie"


class SigningKey:
    def __init__(self, kid: str) -> None:
        self.kid = kid
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.pem = key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode()
        numbers = key.public_key().public_numbers()
        # Without `alg`, which providers may leave out.
        self.jwk = {
            "kty": "RSA",
            "use": "sig",
            "kid": kid,
            "n": _base64url(numbers.n),
            "e": _base64url(numbers.e),
        }

    def sign(self, with_kid: bool = True, **changes: Any) -> str:
        claims = {
            "iss": ISSUER,
            "sub": "user-1",
            "aud": "odie-web",
            "exp": int(time.time()) + 300,
            **changes,
        }
        claims = {name: value for name, value in claims.items() if value is not None}
        headers = {"kid": self.kid} if with_kid else None
        return jwt.encode(claims, self.pem, algorithm="RS256", headers=headers)


def _base64url(number: int) -> str:
    data = number.to_bytes((number.bit_length() + 7) // 8, "big")
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


class Provider:
    """Stands in for the provider's two documents."""

    def __init__(self, *keys: SigningKey) -> None:
        self.keys = list(keys)
        self.jwks_requests = 0

    async def get(self, url: str, timeout: float = 5.0) -> dict[str, Any]:
        if url == f"{ISSUER}/.well-known/openid-configuration":
            return {"jwks_uri": f"{ISSUER}/certs"}
        assert url == f"{ISSUER}/certs"
        self.jwks_requests += 1
        return {"keys": [key.jwk for key in self.keys]}


@pytest.fixture(scope="module")
def keys() -> tuple[SigningKey, SigningKey]:
    return SigningKey("k1"), SigningKey("k2")


@pytest.fixture
def key(keys: tuple[SigningKey, SigningKey]) -> SigningKey:
    return keys[0]


@pytest.fixture
def provider(key: SigningKey, monkeypatch: pytest.MonkeyPatch) -> Provider:
    provider = Provider(key)
    monkeypatch.setattr(oidc, "_http_get_json", provider.get)
    return provider


@pytest.fixture
def validator(provider: Provider) -> OIDCValidator:
    return OIDCValidator(ISSUER, "odie-web", "odie-web", 30, 3600)


async def test_valid_token_returns_claims_and_keys_are_cached(
    validator: OIDCValidator, provider: Provider, key: SigningKey
) -> None:
    for _ in range(2):
        assert (await validator.validate(key.sign()))["sub"] == "user-1"

    assert provider.jwks_requests == 1


@pytest.mark.parametrize(
    "claims",
    [
        {"aud": ["account", "odie-web"]},
        {"aud": "account", "azp": "odie-web"},
        {"aud": None, "azp": "odie-web"},
    ],
    ids=str,
)
async def test_accepted_audiences(
    validator: OIDCValidator, key: SigningKey, claims: dict[str, Any]
) -> None:
    assert await validator.validate(key.sign(**claims))


@pytest.mark.parametrize(
    "claims",
    [
        {"aud": "other", "azp": "other"},
        {"aud": None},
        {"iss": "https://evil.test"},
        {"exp": 1_000_000_000},
        {"exp": None},
    ],
    ids=str,
)
async def test_rejected_claims(
    validator: OIDCValidator, key: SigningKey, claims: dict[str, Any]
) -> None:
    with pytest.raises((ValueError, JWTError)):
        await validator.validate(key.sign(**claims))


async def test_new_signing_key_is_fetched_once(
    validator: OIDCValidator, provider: Provider, keys: tuple[SigningKey, SigningKey]
) -> None:
    old, new = keys
    await validator.validate(old.sign())
    provider.keys.append(new)

    assert await validator.validate(new.sign())
    assert provider.jwks_requests == 2


async def test_unknown_keys_do_not_cause_a_request_each(
    validator: OIDCValidator, provider: Provider, keys: tuple[SigningKey, SigningKey]
) -> None:
    for _ in range(3):
        with pytest.raises(ValueError, match="unknown signing key"):
            await validator.validate(keys[1].sign())

    # The first fetch and one refresh
    assert provider.jwks_requests == 2


async def test_token_without_key_id_works_only_with_a_single_key(
    validator: OIDCValidator, provider: Provider, keys: tuple[SigningKey, SigningKey]
) -> None:
    token = keys[0].sign(with_kid=False)
    assert await validator.validate(token)

    provider.keys.append(keys[1])
    await validator._get_jwks(force=True)
    with pytest.raises(ValueError, match="unknown signing key"):
        await validator.validate(token)


async def test_forged_tokens_are_rejected(
    validator: OIDCValidator, keys: tuple[SigningKey, SigningKey]
) -> None:
    key, other = keys
    symmetric = jwt.encode({"sub": "x"}, "secret", algorithm="HS256", headers={"kid": "k1"})
    with pytest.raises(ValueError, match="wrong alg"):
        await validator.validate(symmetric)

    # Signed with another key under the known ID
    forged = jwt.encode(
        {"iss": ISSUER, "sub": "x", "aud": "odie-web", "exp": int(time.time()) + 300},
        other.pem,
        algorithm="RS256",
        headers={"kid": key.kid},
    )
    with pytest.raises(JWTError):
        await validator.validate(forged)
