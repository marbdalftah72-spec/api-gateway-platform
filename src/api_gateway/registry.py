# Service registry: upstream registration, discovery, health marking.
from .errors import NotFoundError
from .models import Target, Upstream


class ServiceRegistry:
    def __init__(self, upstreams=None):
        self._upstreams = {}
        for upstream in upstreams or []:
            self.register(upstream)

    def register(self, upstream):
        if isinstance(upstream, dict):
            upstream = Upstream.from_dict(upstream)
        self._upstreams[upstream.name] = upstream
        return upstream

    def deregister(self, name):
        return self._upstreams.pop(name, None) is not None

    def get(self, name):
        upstream = self._upstreams.get(name)
        if upstream is None:
            raise NotFoundError("unknown upstream: %s" % name)
        return upstream

    def find(self, name):
        return self._upstreams.get(name)

    def list(self):
        return [self._upstreams[k] for k in sorted(self._upstreams)]

    def names(self):
        return sorted(self._upstreams)

    def add_target(self, upstream_name, target):
        upstream = self.get(upstream_name)
        if isinstance(target, (str, dict)):
            target = Target.from_dict(target)
        if any(t.url == target.url for t in upstream.targets):
            return target
        upstream.targets.append(target)
        return target

    def remove_target(self, upstream_name, url):
        upstream = self.get(upstream_name)
        before = len(upstream.targets)
        upstream.targets = [t for t in upstream.targets if t.url != url]
        return len(upstream.targets) != before

    def mark_health(self, upstream_name, url, healthy):
        upstream = self.get(upstream_name)
        for target in upstream.targets:
            if target.url == url:
                target.healthy = bool(healthy)
                return target
        raise NotFoundError("target %s not in upstream %s" % (url, upstream_name))

    def summary(self):
        rows = []
        for upstream in self.list():
            healthy = len(upstream.healthy_targets())
            rows.append({"name": upstream.name, "strategy": upstream.strategy,
                         "targets": len(upstream.targets), "healthy": healthy,
                         "status": "up" if healthy else "down"})
        return rows

    def __len__(self):
        return len(self._upstreams)

    def __contains__(self, name):
        return name in self._upstreams
