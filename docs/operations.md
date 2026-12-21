# Operations guide

## Running

```bash
PYTHONPATH=src python3 -m api_gateway serve --config examples/gateway.json --port 8080
curl -s localhost:8080/health
curl -s -H "X-API-Key: demo-key-123" localhost:8080/users/42
curl -s localhost:8080/__gateway/health
curl -s -H "Accept: text/plain" localhost:8080/__gateway/metrics
```

The server is `ThreadingHTTPServer`-based and suitable for demos, local
development, and embedding. For internet-facing production traffic, put it
behind a hardened reverse proxy or port the pipeline to your framework of
choice — the subsystems are transport-agnostic.

## Observability

- **Metrics** — `gateway.metrics.summary()` gives totals, error rate,
  per-status/route/consumer/method counters, and latency percentiles
  (avg/p50/p95/p99/max) overall and per route.
- **Prometheus** — `gateway.metrics.prometheus_text()` or the metrics
  endpoint with `Accept: text/plain`.
- **Health** — `gateway.health()` reports each upstream as
  `up` / `degraded` / `down`, target detail, uptime, and circuit breaker
  states. Overall status is `degraded` if any upstream is partially down.
- **Audit log** — pass `audit_path=` to `ApiGateway` for an append-only
  JSONL log of gateway start, route/upstream/key changes, and requests.
- **Reports** — `python -m api_gateway report --format markdown` for a
  human-readable snapshot; `--format json` for tooling.

## Resilience tuning

- **Rate limits**: start with `default_rate_limit` per consumer/IP, then
  tighten hot routes with route-level `rate_limit`/`rate_window`, and give
  trusted consumers their own higher consumer limit.
- **Circuit breakers**: `circuit_failure_threshold` consecutive 5xx or
  exception failures open the circuit; `circuit_reset_timeout` controls
  how soon a half-open trial is allowed. Watch breaker state in health.
- **Retries**: `retry_max_attempts` covers 502/503/504 responses and
  handler exceptions with exponential backoff. Only enable retries for
  idempotent upstreams.
- **Caching**: set `cache_ttl` on safe, hot `GET` routes. Watch
  `cache.stats()` hit rate; invalidate with `cache.invalidate_prefix`.

## Draining and scaling targets

```python
gateway.registry.mark_health("users-svc", "http://users-1:9000", False)
gateway.registry.add_target("users-svc", {"url": "http://users-3:9000", "weight": 2})
gateway.add_route({"id": "v2-users", "path": "/v2/users", "methods": ["GET"],
                   "upstream": "users-svc", "scopes": ["read"]})
```

Changes take effect immediately and are recorded in the audit log.

## Persistence

`persistence.JsonStore` saves config/snapshots atomically (write-temp +
rename). `save_snapshot(path, config, metrics, health)` captures a full
point-in-time state; `load_snapshot(path)` reads it back.

## Testing

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

Clocks and randomness are injectable throughout, so limiter, cache, and
breaker behaviour is tested deterministically without sleeping.
