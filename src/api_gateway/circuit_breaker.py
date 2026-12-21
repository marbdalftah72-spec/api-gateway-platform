# Circuit breaker: closed -> open -> half-open -> closed.
import threading
import time

from .errors import CircuitOpenError

CLOSED = "closed"
OPEN = "open"
HALF_OPEN = "half_open"


class CircuitBreaker:
    def __init__(self, name="default", failure_threshold=5, reset_timeout=30.0,
                 success_threshold=2, clock=None):
        self.name = name
        self.failure_threshold = int(failure_threshold)
        self.reset_timeout = float(reset_timeout)
        self.success_threshold = int(success_threshold)
        self.clock = clock or time.time
        self.state = CLOSED
        self.failure_count = 0
        self.success_count = 0
        self.opened_at = 0.0
        self.total_calls = 0
        self.total_failures = 0
        self._lock = threading.Lock()

    def _refresh_state(self):
        if self.state == OPEN and self.clock() - self.opened_at >= self.reset_timeout:
            self.state = HALF_OPEN
            self.success_count = 0

    def allow(self):
        with self._lock:
            self._refresh_state()
            return self.state != OPEN

    def record_success(self):
        with self._lock:
            self.total_calls += 1
            if self.state == HALF_OPEN:
                self.success_count += 1
                if self.success_count >= self.success_threshold:
                    self.state = CLOSED
                    self.failure_count = 0
                    self.success_count = 0
            else:
                self.failure_count = 0

    def record_failure(self):
        with self._lock:
            self.total_calls += 1
            self.total_failures += 1
            self.failure_count += 1
            if self.state == HALF_OPEN or self.failure_count >= self.failure_threshold:
                self.state = OPEN
                self.opened_at = self.clock()

    def call(self, fn, *args, **kwargs):
        if not self.allow():
            raise CircuitOpenError("circuit %s is open" % self.name)
        try:
            result = fn(*args, **kwargs)
        except Exception:
            self.record_failure()
            raise
        # treat 5xx responses as failures when a status attribute exists
        if getattr(result, "status", 200) >= 500:
            self.record_failure()
        else:
            self.record_success()
        return result

    def reset(self):
        with self._lock:
            self.state = CLOSED
            self.failure_count = 0
            self.success_count = 0

    def status(self):
        with self._lock:
            self._refresh_state()
            return {"name": self.name, "state": self.state,
                    "failure_count": self.failure_count,
                    "total_calls": self.total_calls,
                    "total_failures": self.total_failures,
                    "failure_threshold": self.failure_threshold}


class CircuitBreakerRegistry:
    def __init__(self, **defaults):
        self.defaults = defaults
        self._breakers = {}

    def get(self, name):
        if name not in self._breakers:
            self._breakers[name] = CircuitBreaker(name=name, **self.defaults)
        return self._breakers[name]

    def statuses(self):
        return [b.status() for b in self._breakers.values()]
