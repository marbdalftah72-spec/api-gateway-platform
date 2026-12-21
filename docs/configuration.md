# Configuration

Configuration is a single JSON document. See `examples/gateway.json` for a
complete working example, and generate a starter file with:

```bash
PYTHONPATH=src python3 -m api_gateway init-config --output gateway.json
PYTHONPATH=src python3 -m api_gateway validate --config gateway.json
```

## Top-level sections

| Section | Description |
|---|---|
| `settings` | gateway-wide knobs (see below) |
| `upstreams` | backend services and their targets |
| `routes` | path → upstream mappings |
| `api_keys` | credentials, consumers, scopes |
| `consumers` | consumer tiers and per-consumer limits |

## Settings

| Key | Default | Meaning |
|---|---|---|
| `name` | `api-gateway` | gateway name, sent as `x-gateway` |
| `default_rate_limit` | `1000` | requests per window when a route sets none |
| `default_rate_window` | `60` | rate-limit window in seconds |
| `cache_enabled` | `true` | master switch for the response cache |
| `cache_max_entries` | `512` | LRU capacity |
| `max_body_bytes` | `1048576` | request body size limit (`413` above) |
| `circuit_failure_threshold` | `5` | failures before a circuit opens |
| `circuit_reset_timeout` | `30` | seconds before half-open trial |
| `retry_max_attempts` | `3` | upstream attempts including the first |
| `cors_origin` | `*` | `Access-Control-Allow-Origin` value |

## Upstreams

```json
{"name": "users-svc", "strategy": "weighted",
 "targets": [{"url": "http://users-1:9000", "weight": 2},
             {"url": "http://users-2:9000", "weight": 1}]}
```

Strategies: `round_robin`, `weighted`, `least_connections`, `random`,
`ip_hash`. Targets may carry `"healthy": false` to start drained.

## Routes

```json
{"id": "get-user", "path": "/users/{id}", "methods": ["GET"],
 "upstream": "users-svc", "scopes": ["read"], "cache_ttl": 30,
 "rate_limit": 100, "rate_window": 60, "strip_prefix": "/api",
 "timeout": 30, "tags": ["users"], "auth_required": true}
```

- `path` supports `{param}` segments and a trailing `/*` wildcard.
- `auth_required: false` makes a route public.
- `scopes` are required on the caller's API key.
- `cache_ttl > 0` enables response caching for `GET` requests.
- `strip_prefix` rewrites the path before the upstream handler sees it;
  the original is preserved in `x-original-path`.

## API keys and consumers

```json
{"key": "demo-key-123", "consumer": "demo", "scopes": ["read", "write"],
 "enabled": true, "expires_at": 0}
{"name": "demo", "tier": "pro", "rate_limit": 0}
```

Keys must be at least 8 characters. `expires_at` is epoch seconds
(`0` = never expires). A consumer `rate_limit` overrides route limits.

## Validation rules

`validate` (and config loading) reject: duplicate route ids, duplicate
method+path pairs, duplicate upstream names, routes pointing at unknown
upstreams, unknown methods/strategies, non-HTTP target URLs, weights below
1, negative limits/TTLs, and short API keys. All problems are reported at
once, not one at a time.
