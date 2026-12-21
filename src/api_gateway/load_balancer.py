# Load balancing strategies over healthy upstream targets.
import hashlib
import random
import threading

from .errors import UpstreamError


class LoadBalancer:
    def __init__(self, seed=None):
        self._counters = {}
        self._lock = threading.Lock()
        self._random = random.Random(seed)

    def pick(self, upstream, client_ip="127.0.0.1"):
        targets = upstream.healthy_targets()
        if not targets:
            raise UpstreamError("upstream %s has no healthy targets" % upstream.name)
        strategy = upstream.strategy or "round_robin"
        handler = getattr(self, "_pick_" + strategy, self._pick_round_robin)
        target = handler(upstream, targets, client_ip)
        target.active_connections += 1
        return target

    def release(self, target):
        if target is not None and target.active_connections > 0:
            target.active_connections -= 1

    def _pick_round_robin(self, upstream, targets, client_ip):
        with self._lock:
            idx = self._counters.get(upstream.name, 0)
            self._counters[upstream.name] = idx + 1
        return targets[idx % len(targets)]

    def _pick_weighted(self, upstream, targets, client_ip):
        expanded = []
        for target in targets:
            expanded.extend([target] * max(1, int(target.weight)))
        with self._lock:
            idx = self._counters.get(upstream.name, 0)
            self._counters[upstream.name] = idx + 1
        return expanded[idx % len(expanded)]

    def _pick_least_connections(self, upstream, targets, client_ip):
        return min(targets, key=lambda t: (t.active_connections, t.url))

    def _pick_random(self, upstream, targets, client_ip):
        weights = [max(1, int(t.weight)) for t in targets]
        return self._random.choices(targets, weights=weights, k=1)[0]

    def _pick_ip_hash(self, upstream, targets, client_ip):
        digest = hashlib.sha256(str(client_ip).encode("utf-8")).hexdigest()
        return targets[int(digest[:8], 16) % len(targets)]

    def distribution(self, upstream, samples=100, client_ip="127.0.0.1"):
        counts = {}
        for _ in range(samples):
            target = self.pick(upstream, client_ip=client_ip)
            counts[target.url] = counts.get(target.url, 0) + 1
            self.release(target)
        return counts
