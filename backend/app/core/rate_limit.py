"""Rate limits, counted in the memory of this process."""

import math
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from app.core.errors import rate_limited

# Expired keys are removed when this many are stored.
CLEANUP_SIZE = 10_000


@dataclass(frozen=True)
class RateLimitResult:
    allowed: bool
    remaining: int
    retry_after_seconds: int


class SlidingWindowLimiter:
    """Allows `limit` hits per key in any period of `window_seconds`.

    The counts are lost on a restart and not shared between processes. That is enough for the
    single container on Hugging Face Spaces. More containers need a shared store, such as
    Upstash Redis, behind the same methods.
    """

    def __init__(self, now_fn: Callable[[], float] = time.time) -> None:
        self._now = now_fn
        self._hits: dict[str, deque[float]] = {}
        # When the newest hit of each key leaves its window.
        self._expires: dict[str, float] = {}
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window_seconds: int) -> RateLimitResult:
        """Count a hit if the key is below its limit. A limit of 0 or less denies all hits."""
        return self.check_all([key], limit, window_seconds)

    def check_all(self, keys: Sequence[str], limit: int, window_seconds: int) -> RateLimitResult:
        """Count one hit for every key, or for none of them if any has reached the limit."""
        if limit <= 0:
            return RateLimitResult(False, 0, window_seconds)
        now = self._now()
        with self._lock:
            if len(self._hits) >= CLEANUP_SIZE:
                self._remove_expired(now)
            windows = [self._hits.get(key, deque()) for key in keys]
            for hits in windows:
                while hits and hits[0] <= now - window_seconds:
                    hits.popleft()
            full = [hits for hits in windows if len(hits) >= limit]
            if full:
                wait = max(hits[-limit] + window_seconds - now for hits in full)
                return RateLimitResult(False, 0, max(1, math.ceil(wait)))
            for key, hits in zip(keys, windows, strict=True):
                hits.append(now)
                self._hits[key] = hits
                self._expires[key] = now + window_seconds
            return RateLimitResult(True, limit - max(len(hits) for hits in windows), 0)

    def _remove_expired(self, now: float) -> None:
        for key in [key for key, expires in self._expires.items() if expires <= now]:
            del self._hits[key], self._expires[key]

    def reset(self, key: str | None = None) -> None:
        """Forget the hits of one key, or of all."""
        with self._lock:
            if key is None:
                self._hits.clear()
                self._expires.clear()
            else:
                self._hits.pop(key, None)
                self._expires.pop(key, None)


limiter = SlidingWindowLimiter()


def reset_all() -> None:
    """Forget all hits, for tests."""
    limiter.reset()


def enforce_or_raise(keys: str | Sequence[str], limit: int, window_seconds: int) -> RateLimitResult:
    """Count a hit for one or more keys. Raises a 429 error if any has reached the limit."""
    result = limiter.check_all([keys] if isinstance(keys, str) else keys, limit, window_seconds)
    if not result.allowed:
        raise rate_limited(result.retry_after_seconds)
    return result
