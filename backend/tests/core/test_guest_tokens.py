"""Tests for guest tokens."""

import time

import pytest
from jose import jwt

from app.core.guest_tokens import issue_guest_token, verify_guest_token

SECRET = "secret"


def test_token_is_valid_and_names_the_guest() -> None:
    token, subject = issue_guest_token(SECRET, 60, subject_uuid="abc")

    claims = verify_guest_token(token, SECRET)

    assert subject == claims["sub"] == "guest:abc"
    assert claims["is_guest"] is True
    assert claims["exp"] - claims["iat"] == 60


def test_every_guest_is_different() -> None:
    assert issue_guest_token(SECRET, 60)[1] != issue_guest_token(SECRET, 60)[1]


def test_expired_token_is_rejected_after_the_leeway() -> None:
    token, _ = issue_guest_token(SECRET, 60, now=int(time.time()) - 70)

    assert verify_guest_token(token, SECRET, leeway_seconds=30)
    with pytest.raises(ValueError, match="expired guest token"):
        verify_guest_token(token, SECRET, leeway_seconds=0)


def test_tampered_token_and_wrong_secret_are_rejected() -> None:
    token, _ = issue_guest_token(SECRET, 60)
    other, _ = issue_guest_token(SECRET, 60)
    header, _, signature = token.split(".")

    for bad, secret in [
        (token, "other secret"),
        (f"{header}.{other.split('.')[1]}.{signature}", SECRET),
        ("nonsense", SECRET),
    ]:
        with pytest.raises(ValueError, match="invalid guest token"):
            verify_guest_token(bad, secret)


@pytest.mark.parametrize(
    "change",
    [{"sub": "user-1"}, {"odie_token_type": "x"}, {"is_guest": "yes"}, {"aud": "x"}, {"exp": None}],
    ids=str,
)
def test_tokens_with_other_claims_are_rejected(change: dict[str, str | None]) -> None:
    token, _ = issue_guest_token(SECRET, 60)
    claims = {**jwt.get_unverified_claims(token), **change}
    claims = {name: value for name, value in claims.items() if value is not None}

    with pytest.raises(ValueError, match="invalid guest token"):
        verify_guest_token(jwt.encode(claims, SECRET, algorithm="HS256"), SECRET)
