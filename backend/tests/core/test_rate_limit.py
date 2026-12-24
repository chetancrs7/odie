"""Tests for the sliding window rate limiter."""

import pytest

from app.core import rate_limit
from app.core.errors import AppError
from app.core.rate_limit import SlidingWindowLimiter


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def limiter(clock: Clock) -> SlidingWindowLimiter:
    return SlidingWindowLimiter(now_fn=clock)


def test_allows_up_to_the_limit_and_then_denies(
    limiter: SlidingWindowLimiter, clock: Clock
) -> None:
    assert [limiter.check("a", 2, 60).remaining for _ in range(2)] == [1, 0]
    clock.now += 10.5

    denied = limiter.check("a", 2, 60)

    assert not denied.allowed
    assert denied.retry_after_seconds == 50


def test_allows_again_after_the_window(limiter: SlidingWindowLimiter, clock: Clock) -> None:
    limiter.check("a", 1, 60)
    clock.now += 59.9
    assert not limiter.check("a", 1, 60).allowed
    clock.now += 0.1
    assert limiter.check("a", 1, 60).allowed


def test_denied_hits_do_not_count(limiter: SlidingWindowLimiter, clock: Clock) -> None:
    limiter.check("a", 1, 60)
    for _ in range(5):
        clock.now += 10
        limiter.check("a", 1, 60)
    clock.now += 10

    assert limiter.check("a", 1, 60).allowed


def test_keys_are_separate_and_can_be_reset(limiter: SlidingWindowLimiter) -> None:
    limiter.check("a", 1, 60)
    assert limiter.check("b", 1, 60).allowed

    limiter.reset("a")
    assert limiter.check("a", 1, 60).allowed
    assert not limiter.check("b", 1, 60).allowed

    limiter.reset()
    assert limiter.check("b", 1, 60).allowed


def test_check_all_counts_for_all_keys_or_none(limiter: SlidingWindowLimiter) -> None:
    limiter.check("ip", 1, 60)

    assert not limiter.check_all(["token", "ip"], 1, 60).allowed
    # The denied hit was not counted for the other key.
    assert limiter.check("token", 1, 60).allowed


@pytest.mark.parametrize("limit", [0, -1])
def test_limit_of_zero_or_less_always_denies(limiter: SlidingWindowLimiter, limit: int) -> None:
    result = limiter.check("a", limit, 60)

    assert not result.allowed
    assert result.retry_after_seconds == 60


def test_expired_keys_are_removed(
    limiter: SlidingWindowLimiter, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rate_limit, "CLEANUP_SIZE", 3)
    for key in ("a", "b", "c"):
        limiter.check(key, 1, 60)
    clock.now += 60

    limiter.check("d", 1, 60)

    assert list(limiter._hits) == ["d"]


def test_enforce_raises_with_retry_after() -> None:
    rate_limit.reset_all()
    rate_limit.enforce_or_raise("test", 1, 60)

    with pytest.raises(AppError) as caught:
        rate_limit.enforce_or_raise("test", 1, 60)

    rate_limit.reset_all()
    assert caught.value.status_code == 429
    assert caught.value.headers == {"Retry-After": "60"}
