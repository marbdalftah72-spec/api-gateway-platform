# Gateway configuration: parsing, defaults, serialisation, file loading.
import json
import os
from dataclasses import dataclass, field

from .errors import ConfigError, ValidationError
from .models import ApiKey, Consumer, Route, Upstream
from .validation import validate_config

DEFAULT_SETTINGS = {
    "name": "api-gateway",
    "default_rate_limit": 1000,
    "default_rate_window": 60.0,
    "cache_enabled": True,
    "cache_max_entries": 512,
    "max_body_bytes": 1024 * 1024,
    "circuit_failure_threshold": 5,
    "circuit_reset_timeout": 30.0,
    "retry_max_attempts": 3,
    "cors_origin": "*",
}


@dataclass
class GatewayConfig:
    routes: list = field(default_factory=list)
    upstreams: list = field(default_factory=list)
    api_keys: list = field(default_factory=list)
    consumers: list = field(default_factory=list)
    settings: dict = field(default_factory=lambda: dict(DEFAULT_SETTINGS))

    @classmethod
    def from_dict(cls, data, validate=True):
        if validate:
            errors = validate_config(data)
            if errors:
                raise ValidationError("invalid gateway configuration", errors)
        settings = dict(DEFAULT_SETTINGS)
        settings.update(data.get("settings", {}) or {})
        return cls(
            routes=[Route.from_dict(r) for r in data.get("routes", [])],
            upstreams=[Upstream.from_dict(u) for u in data.get("upstreams", [])],
            api_keys=[ApiKey.from_dict(k) for k in data.get("api_keys", [])],
            consumers=[Consumer.from_dict(c) for c in data.get("consumers", [])],
            settings=settings)

    @classmethod
    def from_file(cls, path):
        if not os.path.exists(path):
            raise ConfigError("config file not found: %s" % path)
        with open(path, "r", encoding="utf-8") as fh:
            try:
                data = json.load(fh)
            except ValueError as exc:
                raise ConfigError("config file is not valid JSON: %s" % exc)
        return cls.from_dict(data)

    def to_dict(self, reveal_keys=False):
        return {
            "settings": dict(self.settings),
            "upstreams": [u.to_dict() for u in self.upstreams],
            "routes": [r.to_dict() for r in self.routes],
            "api_keys": [k.to_dict(reveal=reveal_keys) for k in self.api_keys],
            "consumers": [c.to_dict() for c in self.consumers],
        }

    def setting(self, name, default=None):
        return self.settings.get(name, DEFAULT_SETTINGS.get(name, default))

    def consumer(self, name):
        for consumer in self.consumers:
            if consumer.name == name:
                return consumer
        return None

    def summary(self):
        return {"name": self.setting("name"), "routes": len(self.routes),
                "upstreams": len(self.upstreams),
                "targets": sum(len(u.targets) for u in self.upstreams),
                "api_keys": len(self.api_keys),
                "consumers": len(self.consumers)}


def default_config():
    return GatewayConfig.from_dict({
        "settings": {"name": "demo-gateway"},
        "upstreams": [
            {"name": "users-svc", "targets": [{"url": "http://users-1:9000"},
                                              {"url": "http://users-2:9000"}]},
            {"name": "public-svc", "targets": [{"url": "http://public:9002"}]},
        ],
        "routes": [
            {"id": "health", "path": "/health", "methods": ["GET"],
             "upstream": "public-svc", "auth_required": False},
            {"id": "list-users", "path": "/users", "methods": ["GET"],
             "upstream": "users-svc", "scopes": ["read"], "cache_ttl": 30},
            {"id": "get-user", "path": "/users/{id}", "methods": ["GET"],
             "upstream": "users-svc", "scopes": ["read"]},
            {"id": "create-user", "path": "/users", "methods": ["POST"],
             "upstream": "users-svc", "scopes": ["write"]},
        ],
        "api_keys": [{"key": "demo-key-123", "consumer": "demo",
                      "scopes": ["read", "write"]}],
        "consumers": [{"name": "demo", "tier": "pro"}],
    })


def load_config(path=None):
    if path:
        return GatewayConfig.from_file(path)
    return default_config()
