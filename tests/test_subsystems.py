import unittest

from api_gateway.cache import ResponseCache
from api_gateway.circuit_breaker import CircuitBreaker
from api_gateway.errors import CircuitOpenError, UpstreamError
from api_gateway.load_balancer import LoadBalancer
from api_gateway.metrics import MetricsCollector
from api_gateway.middleware import (BodySizeLimitMiddleware, CorsMiddleware,
                                    build_chain)
from api_gateway.models import Request, Response, Target, Upstream
from api_gateway.rate_limiter import (FixedWindowLimiter, RateLimiter,
                                      SlidingWindowLimiter, TokenBucket)
from api_gateway.registry import ServiceRegistry
from api_gateway.retry import RetryPolicy
from api_gateway.transform import (apply_header_rules, rewrite_path,
                                   strip_hop_by_hop)


class FakeClock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t

    def advance(self, seconds):
        self.t += seconds


class LoadBalancerTests(unittest.TestCase):
    def upstream(self, strategy="round_robin"):
        return Upstream("svc", [Target("http://a:1"), Target("http://b:1")],
                        strategy=strategy)

    def test_round_robin_alternates(self):
        lb, up = LoadBalancer(), self.upstream()
        picks = [lb.pick(up).url for _ in range(4)]
        self.assertEqual(picks, ["http://a:1", "http://b:1"] * 2)

    def test_weighted_distribution(self):
        up = Upstream("svc", [Target("http://a:1", weight=3),
                              Target("http://b:1", weight=1)],
                      strategy="weighted")
        dist = LoadBalancer().distribution(up, samples=8)
        self.assertEqual(dist, {"http://a:1": 6, "http://b:1": 2})

    def test_least_connections(self):
        up = self.upstream("least_connections")
        up.targets[0].active_connections = 5
        self.assertEqual(LoadBalancer().pick(up).url, "http://b:1")

    def test_ip_hash_sticky(self):
        lb, up = LoadBalancer(), self.upstream("ip_hash")
        first = lb.pick(up, client_ip="10.0.0.9").url
        for _ in range(5):
            self.assertEqual(lb.pick(up, client_ip="10.0.0.9").url, first)

    def test_unhealthy_skipped_and_none_healthy_raises(self):
        up = self.upstream()
        up.targets[0].healthy = False
        self.assertEqual(LoadBalancer().pick(up).url, "http://b:1")
        up.targets[1].healthy = False
        with self.assertRaises(UpstreamError):
            LoadBalancer().pick(up)

    def test_random_seeded_deterministic(self):
        picks1 = [LoadBalancer(seed=7).pick(self.upstream("random")).url]
        lb = LoadBalancer(seed=7)
        self.assertEqual(lb.pick(self.upstream("random")).url, picks1[0])


class RateLimiterTests(unittest.TestCase):
    def test_token_bucket_refills(self):
        clock = FakeClock()
        bucket = TokenBucket(capacity=2, refill_per_second=1.0, clock=clock)
        self.assertTrue(bucket.allow())
        self.assertTrue(bucket.allow())
        self.assertFalse(bucket.allow())
        self.assertGreater(bucket.retry_after(), 0)
        clock.advance(1.0)
        self.assertTrue(bucket.allow())

    def test_fixed_window(self):
        clock = FakeClock()
        limiter = FixedWindowLimiter(limit=2, window_seconds=60, clock=clock)
        self.assertTrue(limiter.allow("k"))
        self.assertTrue(limiter.allow("k"))
        self.assertFalse(limiter.allow("k"))
        self.assertEqual(limiter.remaining("k"), 0)
        clock.advance(61)
        self.assertTrue(limiter.allow("k"))

    def test_sliding_window(self):
        clock = FakeClock()
        limiter = SlidingWindowLimiter(limit=2, window_seconds=10, clock=clock)
        self.assertTrue(limiter.allow("k"))
        clock.advance(5)
        self.assertTrue(limiter.allow("k"))
        self.assertFalse(limiter.allow("k"))
        clock.advance(6)  # first hit ages out
        self.assertTrue(limiter.allow("k"))

    def test_rate_limiter_manager(self):
        limiter = RateLimiter()
        self.assertTrue(limiter.check("k", 1, 60)["allowed"])
        result = limiter.check("k", 1, 60)
        self.assertFalse(result["allowed"])
        self.assertTrue(limiter.check("k", 0, 60)["allowed"])  # unlimited


class CacheTests(unittest.TestCase):
    def test_set_get_and_stats(self):
        cache = ResponseCache()
        cache.set("k", Response.json({"a": 1}), ttl=60)
        hit = cache.get("k")
        self.assertEqual(hit.json_body(), {"a": 1})
        self.assertIsNone(cache.get("missing"))
        stats = cache.stats()
        self.assertEqual((stats["hits"], stats["misses"]), (1, 1))
        self.assertEqual(stats["hit_rate"], 0.5)

    def test_ttl_expiry(self):
        clock = FakeClock()
        cache = ResponseCache(clock=clock)
        cache.set("k", Response.text("v"), ttl=10)
        clock.advance(11)
        self.assertIsNone(cache.get("k"))

    def test_lru_eviction(self):
        cache = ResponseCache(max_entries=2)
        for key in ("a", "b", "c"):
            cache.set(key, Response.text(key), ttl=60)
        self.assertIsNone(cache.get("a"))
        self.assertIsNotNone(cache.get("c"))
        self.assertEqual(cache.stats()["evictions"], 1)

    def test_invalidate_prefix(self):
        cache = ResponseCache()
        cache.set("GET /users", Response.text("1"), ttl=60)
        cache.set("GET /users/1", Response.text("2"), ttl=60)
        cache.set("GET /orders", Response.text("3"), ttl=60)
        self.assertEqual(cache.invalidate_prefix("GET /users"), 2)
        self.assertEqual(len(cache), 1)


class CircuitBreakerTests(unittest.TestCase):
    def test_opens_after_threshold(self):
        breaker = CircuitBreaker(failure_threshold=2, reset_timeout=30)
        for _ in range(2):
            with self.assertRaises(ValueError):
                breaker.call(lambda: (_ for _ in ()).throw(ValueError("boom")))
        self.assertEqual(breaker.status()["state"], "open")
        with self.assertRaises(CircuitOpenError):
            breaker.call(lambda: Response.json({}))

    def test_half_open_recovers(self):
        clock = FakeClock()
        breaker = CircuitBreaker(failure_threshold=1, reset_timeout=10,
                                 success_threshold=1, clock=clock)
        breaker.record_failure()
        self.assertFalse(breaker.allow())
        clock.advance(11)
        self.assertTrue(breaker.allow())
        breaker.record_success()
        self.assertEqual(breaker.status()["state"], "closed")

    def test_5xx_counts_as_failure(self):
        breaker = CircuitBreaker(failure_threshold=1)
        breaker.call(lambda: Response.json({}, status=503))
        self.assertEqual(breaker.status()["state"], "open")


class RetryTests(unittest.TestCase):
    def test_backoff_delays(self):
        policy = RetryPolicy(max_attempts=4, base_delay=0.1, backoff_factor=2)
        self.assertEqual(policy.delays(), [0.1, 0.2, 0.4])

    def test_execute_retries_then_succeeds(self):
        attempts = {"n": 0}

        def flaky():
            attempts["n"] += 1
            return Response.json({}, status=503 if attempts["n"] < 3 else 200)

        result = RetryPolicy(max_attempts=3).execute(flaky, sleep=lambda s: None)
        self.assertEqual(result.status, 200)
        self.assertEqual(attempts["n"], 3)

    def test_execute_reraises_after_exhaustion(self):
        def always_fail():
            raise RuntimeError("down")

        with self.assertRaises(RuntimeError):
            RetryPolicy(max_attempts=2).execute(always_fail, sleep=lambda s: None)


class RegistryMetricsTransformTests(unittest.TestCase):
    def test_registry_health_and_summary(self):
        registry = ServiceRegistry([{"name": "svc", "targets": [
            {"url": "http://a:1"}, {"url": "http://b:1"}]}])
        registry.mark_health("svc", "http://a:1", False)
        summary = registry.summary()
        self.assertEqual(summary[0]["healthy"], 1)
        self.assertEqual(summary[0]["status"], "up")
        registry.add_target("svc", "http://c:1")
        self.assertEqual(len(registry.get("svc").targets), 3)
        self.assertTrue(registry.remove_target("svc", "http://c:1"))

    def test_metrics_summary_and_prometheus(self):
        metrics = MetricsCollector()
        metrics.record("get-user", "GET", 200, 10, consumer="alice")
        metrics.record("get-user", "GET", 500, 30, consumer="alice")
        metrics.record("list", "GET", 429, 5)
        summary = metrics.summary()
        self.assertEqual(summary["total_requests"], 3)
        self.assertEqual(summary["errors"], 2)
        self.assertEqual(summary["rate_limited"], 1)
        self.assertIn("gateway_requests_total 3", metrics.prometheus_text())

    def test_header_rules_and_rewrite(self):
        headers = apply_header_rules({"X-Old": "1", "Keep": "2"},
                                     add={"X-New": "3"}, remove=["keep"],
                                     rename={"x-old": "x-renamed"})
        self.assertEqual(headers, {"x-renamed": "1", "x-new": "3"})
        self.assertEqual(rewrite_path("/api/users/1", strip_prefix="/api"),
                         "/users/1")
        self.assertNotIn("host", strip_hop_by_hop({"Host": "h", "X-A": "1"}))

    def test_middleware_cors_and_body_limit(self):
        chain = build_chain([CorsMiddleware(), BodySizeLimitMiddleware(4)],
                            lambda req: Response.json({"ok": True}))
        preflight = chain(Request("OPTIONS", "/x"))
        self.assertEqual(preflight.status, 204)
        self.assertIn("access-control-allow-origin", preflight.headers)
        too_big = chain(Request("POST", "/x", body=b"12345"))
        self.assertEqual(too_big.status, 413)


if __name__ == "__main__":
    unittest.main()
