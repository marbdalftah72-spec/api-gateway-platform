# Health aggregation over upstreams, targets, and circuit breakers.
import time


class HealthChecker:
    def __init__(self, registry, breakers=None, clock=None):
        self.registry = registry
        self.breakers = breakers
        self.clock = clock or time.time
        self.started_at = self.clock()

    def check_upstream(self, name):
        upstream = self.registry.find(name)
        if upstream is None:
            return {"name": name, "status": "unknown", "targets": []}
        targets = [{"url": t.url, "healthy": t.healthy, "weight": t.weight,
                    "active_connections": t.active_connections}
                   for t in upstream.targets]
        healthy = sum(1 for t in targets if t["healthy"])
        if healthy == len(targets) and targets:
            status = "up"
        elif healthy:
            status = "degraded"
        else:
            status = "down"
        return {"name": name, "status": status, "strategy": upstream.strategy,
                "healthy_targets": healthy, "total_targets": len(targets),
                "targets": targets}

    def check_all(self):
        upstreams = [self.check_upstream(name) for name in self.registry.names()]
        statuses = [u["status"] for u in upstreams]
        if all(s == "up" for s in statuses):
            overall = "up"
        elif any(s == "up" for s in statuses) or "degraded" in statuses:
            overall = "degraded"
        else:
            overall = "down" if statuses else "up"
        result = {"status": overall,
                  "uptime_seconds": round(self.clock() - self.started_at, 3),
                  "upstreams": upstreams}
        if self.breakers is not None:
            result["circuit_breakers"] = self.breakers.statuses()
        return result

    def is_healthy(self):
        return self.check_all()["status"] in ("up", "degraded")
