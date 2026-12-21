# Core data models: routes, upstreams, consumers, keys, requests, responses.
from dataclasses import dataclass, field

from .utils import generate_id, json_dumps, normalize_headers, normalize_path, parse_query

HTTP_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")


@dataclass
class Target:
    url: str
    weight: int = 1
    healthy: bool = True
    active_connections: int = 0

    @classmethod
    def from_dict(cls, data):
        if isinstance(data, str):
            return cls(url=data)
        return cls(url=data["url"], weight=int(data.get("weight", 1)),
                   healthy=bool(data.get("healthy", True)))

    def to_dict(self):
        return {"url": self.url, "weight": self.weight, "healthy": self.healthy}


@dataclass
class Upstream:
    name: str
    targets: list = field(default_factory=list)
    strategy: str = "round_robin"

    @classmethod
    def from_dict(cls, data):
        return cls(name=data["name"],
                   targets=[Target.from_dict(t) for t in data.get("targets", [])],
                   strategy=data.get("strategy", "round_robin"))

    def to_dict(self):
        return {"name": self.name, "strategy": self.strategy,
                "targets": [t.to_dict() for t in self.targets]}

    def healthy_targets(self):
        return [t for t in self.targets if t.healthy]


@dataclass
class Route:
    id: str
    path: str
    upstream: str
    methods: list = field(default_factory=lambda: ["GET"])
    auth_required: bool = True
    scopes: list = field(default_factory=list)
    strip_prefix: str = ""
    rate_limit: int = 0          # requests per window; 0 = gateway default
    rate_window: float = 60.0
    cache_ttl: float = 0.0       # seconds; 0 = no caching
    timeout: float = 30.0
    tags: list = field(default_factory=list)
    enabled: bool = True

    def __post_init__(self):
        self.path = normalize_path(self.path) if "*" not in self.path else self.path
        self.methods = [m.upper() for m in self.methods]

    @classmethod
    def from_dict(cls, data):
        return cls(
            id=data["id"], path=data["path"], upstream=data["upstream"],
            methods=list(data.get("methods", ["GET"])),
            auth_required=bool(data.get("auth_required", True)),
            scopes=list(data.get("scopes", [])),
            strip_prefix=data.get("strip_prefix", ""),
            rate_limit=int(data.get("rate_limit", 0)),
            rate_window=float(data.get("rate_window", 60.0)),
            cache_ttl=float(data.get("cache_ttl", 0.0)),
            timeout=float(data.get("timeout", 30.0)),
            tags=list(data.get("tags", [])),
            enabled=bool(data.get("enabled", True)))

    def to_dict(self):
        return {"id": self.id, "path": self.path, "upstream": self.upstream,
                "methods": list(self.methods), "auth_required": self.auth_required,
                "scopes": list(self.scopes), "strip_prefix": self.strip_prefix,
                "rate_limit": self.rate_limit, "rate_window": self.rate_window,
                "cache_ttl": self.cache_ttl, "timeout": self.timeout,
                "tags": list(self.tags), "enabled": self.enabled}

    def specificity(self):
        score = 0
        for seg in self.path.split("/"):
            if seg == "*":
                score += 1
            elif seg.startswith("{"):
                score += 10
            elif seg:
                score += 100
        return score


@dataclass
class Consumer:
    name: str
    tier: str = "free"
    rate_limit: int = 0

    @classmethod
    def from_dict(cls, data):
        return cls(name=data["name"], tier=data.get("tier", "free"),
                   rate_limit=int(data.get("rate_limit", 0)))

    def to_dict(self):
        return {"name": self.name, "tier": self.tier, "rate_limit": self.rate_limit}


@dataclass
class ApiKey:
    key: str
    consumer: str
    scopes: list = field(default_factory=list)
    enabled: bool = True
    expires_at: float = 0.0      # epoch seconds; 0 = never

    @classmethod
    def from_dict(cls, data):
        return cls(key=data["key"], consumer=data["consumer"],
                   scopes=list(data.get("scopes", [])),
                   enabled=bool(data.get("enabled", True)),
                   expires_at=float(data.get("expires_at", 0.0)))

    def to_dict(self, reveal=False):
        shown = self.key if reveal else (self.key[:4] + "***" if len(self.key) > 4 else "***")
        return {"key": shown, "consumer": self.consumer, "scopes": list(self.scopes),
                "enabled": self.enabled, "expires_at": self.expires_at}

    def has_scopes(self, required):
        return set(required or []).issubset(set(self.scopes))


@dataclass
class Request:
    method: str = "GET"
    path: str = "/"
    headers: dict = field(default_factory=dict)
    query: dict = field(default_factory=dict)
    body: object = b""
    client_ip: str = "127.0.0.1"
    request_id: str = field(default_factory=lambda: generate_id("req"))
    consumer: object = None
    api_key: object = None

    def __post_init__(self):
        self.method = self.method.upper()
        if "?" in self.path and not self.query:
            self.query = parse_query(self.path)
        self.path = normalize_path(self.path)
        self.headers = normalize_headers(self.headers)
        if isinstance(self.body, str):
            self.body = self.body.encode("utf-8")
        elif self.body is None:
            self.body = b""

    def header(self, name, default=None):
        return self.headers.get(name.lower(), default)

    def json_body(self):
        from .utils import json_loads
        return json_loads(self.body, default=None)

    def cache_key(self):
        return "%s %s?%s" % (self.method, self.path,
                              json_dumps(self.query))


@dataclass
class Response:
    status: int = 200
    headers: dict = field(default_factory=dict)
    body: object = b""

    def __post_init__(self):
        self.headers = normalize_headers(self.headers)
        if isinstance(self.body, str):
            self.body = self.body.encode("utf-8")
        elif self.body is None:
            self.body = b""

    @classmethod
    def json(cls, obj, status=200, headers=None):
        merged = {"content-type": "application/json"}
        merged.update(normalize_headers(headers))
        return cls(status=status, headers=merged, body=json_dumps(obj))

    @classmethod
    def text(cls, text, status=200, headers=None):
        merged = {"content-type": "text/plain; charset=utf-8"}
        merged.update(normalize_headers(headers))
        return cls(status=status, headers=merged, body=text)

    @classmethod
    def error(cls, err):
        return cls.json(err.to_dict(), status=err.status)

    def json_body(self):
        from .utils import json_loads
        return json_loads(self.body, default=None)

    @property
    def is_success(self):
        return 200 <= self.status < 300

    @property
    def is_server_error(self):
        return self.status >= 500

    def copy(self):
        return Response(self.status, dict(self.headers), bytes(self.body))
