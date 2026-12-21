# Metrics: counters, per-route/status aggregates, latency percentiles,
# Prometheus-style text export.
import threading
from collections import Counter, defaultdict

from .utils import percentile


class MetricsCollector:
    def __init__(self):
        self._lock = threading.Lock()
        self.total_requests = 0
        self.by_status = Counter()
        self.by_route = Counter()
        self.by_consumer = Counter()
        self.by_method = Counter()
        self.errors = 0
        self.cache_hits = 0
        self.rate_limited = 0
        self._latencies = defaultdict(list)
        self._all_latencies = []

    def record(self, route_id, method, status, latency_ms=0.0, consumer=None,
               cache_hit=False):
        with self._lock:
            self.total_requests += 1
            self.by_status[int(status)] += 1
            self.by_route[route_id or "unmatched"] += 1
            self.by_method[method] += 1
            if consumer:
                self.by_consumer[consumer] += 1
            if int(status) >= 400:
                self.errors += 1
            if int(status) == 429:
                self.rate_limited += 1
            if cache_hit:
                self.cache_hits += 1
            self._latencies[route_id or "unmatched"].append(float(latency_ms))
            self._all_latencies.append(float(latency_ms))

    def latency_summary(self, route_id=None):
        values = self._latencies.get(route_id, []) if route_id else self._all_latencies
        if not values:
            return {"count": 0, "avg_ms": 0.0, "p50_ms": 0.0, "p95_ms": 0.0,
                    "p99_ms": 0.0, "max_ms": 0.0}
        return {"count": len(values),
                "avg_ms": round(sum(values) / len(values), 3),
                "p50_ms": round(percentile(values, 50), 3),
                "p95_ms": round(percentile(values, 95), 3),
                "p99_ms": round(percentile(values, 99), 3),
                "max_ms": round(max(values), 3)}

    def summary(self):
        total = self.total_requests
        return {
            "total_requests": total,
            "errors": self.errors,
            "error_rate": round(self.errors / total, 4) if total else 0.0,
            "rate_limited": self.rate_limited,
            "cache_hits": self.cache_hits,
            "by_status": {str(k): v for k, v in sorted(self.by_status.items())},
            "by_route": dict(self.by_route.most_common()),
            "by_consumer": dict(self.by_consumer.most_common()),
            "by_method": dict(self.by_method.most_common()),
            "latency": self.latency_summary(),
            "route_latency": {r: self.latency_summary(r) for r in self.by_route},
        }

    def prometheus_text(self):
        lines = ["# HELP gateway_requests_total Total gateway requests",
                 "# TYPE gateway_requests_total counter",
                 "gateway_requests_total %d" % self.total_requests,
                 "# HELP gateway_errors_total Total error responses",
                 "# TYPE gateway_errors_total counter",
                 "gateway_errors_total %d" % self.errors]
        for status, count in sorted(self.by_status.items()):
            lines.append('gateway_responses_total{status="%d"} %d' % (status, count))
        for route, count in sorted(self.by_route.items()):
            lines.append('gateway_route_requests_total{route="%s"} %d'
                         % (route, count))
        lat = self.latency_summary()
        lines.append("gateway_latency_p95_ms %.3f" % lat["p95_ms"])
        return "\n".join(lines) + "\n"

    def reset(self):
        self.__init__()
