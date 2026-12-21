# Rate limiting: token bucket, fixed window, sliding window.
import threading
import time
from collections import deque

from .errors import RateLimitError


class TokenBucket:
    def __init__(self, capacity, refill_per_second, clock=None):
        self.capacity = float(capacity)
        self.refill = float(refill_per_second)
        self.tokens = float(capacity)
        self.clock = clock or time.time
        self.updated = self.clock()
        self._lock = threading.Lock()

    def _refill(self):
        now = self.clock()
        elapsed = max(0.0, now - self.updated)
        self.tokens = min(self.capacity, self.tokens + elapsed * self.refill)
        self.updated = now

    def allow(self, cost=1.0):
        with self._lock:
            self._refill()
            if self.tokens >= cost:
                self.tokens -= cost
                return True
            return False

    def retry_after(self, cost=1.0):
        with self._lock:
            self._refill()
            if self.tokens >= cost or self.refill <= 0:
                return 0.0
            return (cost - self.tokens) / self.refill

    def remaining(self):
        with self._lock:
            self._refill()
            return int(self.tokens)


class FixedWindowLimiter:
    def __init__(self, limit, window_seconds=60.0, clock=None):
        self.limit = int(limit)
        self.window = float(window_seconds)
        self.clock = clock or time.time
        self._buckets = {}
        self._lock = threading.Lock()

    def _window_start(self):
        now = self.clock()
        return int(now // self.window) * self.window

    def allow(self, key):
        with self._lock:
            start = self._window_start()
            bucket_key = (key, start)
            count = self._buckets.get(bucket_key, 0)
            if count >= self.limit:
                return False
            self._buckets[bucket_key] = count + 1
            # prune old windows opportunistically
            for old in [k for k in self._buckets if k[1] < start]:
                del self._buckets[old]
            return True

    def remaining(self, key):
        with self._lock:
            count = self._buckets.get((key, self._window_start()), 0)
            return max(0, self.limit - count)

    def retry_after(self, key):
        return max(0.0, self._window_start() + self.window - self.clock())


class SlidingWindowLimiter:
    def __init__(self, limit, window_seconds=60.0, clock=None):
        self.limit = int(limit)
        self.window = float(window_seconds)
        self.clock = clock or time.time
        self._hits = {}
        self._lock = threading.Lock()

    def _prune(self, key, now):
        hits = self._hits.setdefault(key, deque())
        cutoff = now - self.window
        while hits and hits[0] <= cutoff:
            hits.popleft()
        return hits

    def allow(self, key):
        with self._lock:
            now = self.clock()
            hits = self._prune(key, now)
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            return True

    def remaining(self, key):
        with self._lock:
            hits = self._prune(key, self.clock())
            return max(0, self.limit - len(hits))

    def retry_after(self, key):
        with self._lock:
            now = self.clock()
            hits = self._prune(key, now)
            if len(hits) < self.limit or not hits:
                return 0.0
            return max(0.0, hits[0] + self.window - now)


class RateLimiter:
    # Manager: one sliding-window limiter per (limit, window) configuration.
    def __init__(self, clock=None):
        self.clock = clock or time.time
        self._limiters = {}

    def _limiter(self, limit, window):
        key = (int(limit), float(window))
        if key not in self._limiters:
            self._limiters[key] = SlidingWindowLimiter(limit, window, clock=self.clock)
        return self._limiters[key]

    def check(self, key, limit, window=60.0):
        if not limit or int(limit) <= 0:
            return {"allowed": True, "remaining": -1, "retry_after": 0.0}
        limiter = self._limiter(limit, window)
        allowed = limiter.allow(key)
        return {"allowed": allowed, "remaining": limiter.remaining(key),
                "retry_after": 0.0 if allowed else limiter.retry_after(key)}

    def enforce(self, key, limit, window=60.0):
        result = self.check(key, limit, window)
        if not result["allowed"]:
            raise RateLimitError(retry_after=result["retry_after"] or window)
        return result

    def reset(self):
        self._limiters.clear()
