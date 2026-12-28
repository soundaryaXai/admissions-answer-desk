from collections import deque
from threading import Lock
import time


class SlidingWindowRateLimiter:
    """In-memory per-client sliding-window rate limiter for public demo protection (R8)."""

    def __init__(self, max_requests: int, window_seconds: int = 60):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = {}
        self._lock = Lock()

    def allow(self, client_key: str, now: float | None = None) -> tuple[bool, int]:
        """Check whether a request is allowed.

        Returns (allowed, retry_after_seconds).
        """
        current = time.monotonic() if now is None else now
        cutoff = current - self.window_seconds

        with self._lock:
            bucket = self._hits.setdefault(client_key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= self.max_requests:
                retry_after = max(1, int(bucket[0] + self.window_seconds - current) + 1)
                return False, retry_after

            bucket.append(current)
            return True, 0
