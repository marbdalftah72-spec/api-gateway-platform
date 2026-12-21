# Retry policy with exponential backoff (deterministic, test-friendly).
import random
import time


class RetryPolicy:
    def __init__(self, max_attempts=3, base_delay=0.1, max_delay=5.0,
                 backoff_factor=2.0, retry_statuses=(502, 503, 504),
                 jitter=0.0, seed=None):
        self.max_attempts = max(1, int(max_attempts))
        self.base_delay = float(base_delay)
        self.max_delay = float(max_delay)
        self.backoff_factor = float(backoff_factor)
        self.retry_statuses = tuple(retry_statuses)
        self.jitter = float(jitter)
        self._random = random.Random(seed)

    def delay_for(self, attempt):
        # attempt is 1-based for the first retry
        delay = self.base_delay * (self.backoff_factor ** (attempt - 1))
        delay = min(delay, self.max_delay)
        if self.jitter:
            delay += self._random.uniform(0, self.jitter)
        return round(delay, 6)

    def delays(self):
        return [self.delay_for(i) for i in range(1, self.max_attempts)]

    def should_retry_status(self, status, attempt):
        return attempt < self.max_attempts and status in self.retry_statuses

    def should_retry_exception(self, exc, attempt):
        return attempt < self.max_attempts

    def execute(self, fn, sleep=None):
        sleep = sleep if sleep is not None else time.sleep
        attempt = 0
        while True:
            attempt += 1
            try:
                result = fn()
            except Exception:
                if not self.should_retry_exception(None, attempt):
                    raise
                sleep(self.delay_for(attempt))
                continue
            status = getattr(result, "status", 200)
            if self.should_retry_status(status, attempt):
                sleep(self.delay_for(attempt))
                continue
            return result

    def to_dict(self):
        return {"max_attempts": self.max_attempts, "base_delay": self.base_delay,
                "max_delay": self.max_delay, "backoff_factor": self.backoff_factor,
                "retry_statuses": list(self.retry_statuses)}
