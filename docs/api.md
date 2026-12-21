# API reference

## Python API

```python
from api_gateway import ApiGateway, GatewayConfig, Request, Response
```

### ApiGateway

| Member | Description |
|---|---|
| `ApiGateway(config=None, handlers=None, audit_path=None)` | build from a `GatewayConfig`, dict, or defaults |
| `handle(request) -> Response` | run one request through the full pipeline |
| `get/post/put/delete(path, **kw)` | convenience verb helpers |
| `register_handler(upstream, fn)` | `fn(request, route, params, target)` returning `Response`, dict, list, str, or `None` |
| `add_route(route)` / `add_upstream(up)` / `add_api_key(key)` | runtime registration (accepts dicts) |
| `health()` | aggregated health dict |
| `report()` | full report dict (config, metrics, health, cache) |
| `metrics`, `cache`, `router`, `registry`, `auth`, `breakers` | subsystem access |

### Request / Response

`Request(method, path, headers={}, query={}, body=b"", client_ip=...)` —
headers are normalised to lowercase; `?query` in the path is parsed;
`request.json_body()`, `request.header(name)`.

`Response(status, headers, body)`, `Response.json(obj, status=200)`,
`Response.text(text)`, `Response.error(gateway_error)`,
`response.json_body()`, `response.is_success`.

### Subsystems (usable standalone)

- `Router(routes).match(method, path) -> (route, params)`
- `ServiceRegistry` — register/deregister/mark_health/summary
- `LoadBalancer(seed=...).pick(upstream, client_ip)` / `.release(target)`
- `Authenticator(keys).authenticate(request, scopes)`;
  `sign_request` / `verify_signature` for HMAC
- `TokenBucket`, `FixedWindowLimiter`, `SlidingWindowLimiter`, `RateLimiter`
- `ResponseCache(max_entries, default_ttl)` with `stats()`
- `CircuitBreaker(...).call(fn)`, `CircuitBreakerRegistry`
- `RetryPolicy(...).execute(fn)`, `.delays()`
- `MetricsCollector.record(...)`, `.summary()`, `.prometheus_text()`
- `validate_config(dict) -> [errors]`, `validate_payload(data, schema)`

## HTTP interface

Start the server:

```bash
PYTHONPATH=src python3 -m api_gateway serve --config examples/gateway.json --port 8080
```

Then call routes normally, plus the built-in endpoints:

| Endpoint | Description |
|---|---|
| `GET /__gateway/health` | aggregated health JSON |
| `GET /__gateway/metrics` | metrics JSON, or Prometheus text with `Accept: text/plain` |
| `GET /__gateway/routes` | configured routes |
| `GET /__gateway/report` | full report JSON |

Authentication: send `X-API-Key: <key>` or `Authorization: Bearer <key>`.
Responses include `x-request-id`, `x-gateway`, `x-gateway-route`,
`x-upstream`, `x-upstream-target`, `x-cache`, and
`x-rate-limit-remaining` headers where applicable.

Error responses are JSON: `{"error": {"code": ..., "message": ..., "status": ...}}`
with codes `not_found` (404), `method_not_allowed` (405), `unauthorized`
(401), `forbidden` (403), `rate_limited` (429, plus `Retry-After`),
`payload_too_large` (413), `bad_gateway` (502), `circuit_open` (503).

## CLI

```
python -m api_gateway demo      [--config PATH]
python -m api_gateway validate  --config PATH
python -m api_gateway routes    [--config PATH]
python -m api_gateway simulate  [--config PATH] --method GET --path /users/42
                                --api-key KEY [--body JSON] [--header "K: V"]
python -m api_gateway report    [--config PATH] [--format text|markdown|json]
python -m api_gateway health    [--config PATH]
python -m api_gateway init-config [--output gateway.json]
python -m api_gateway serve     [--config PATH] [--host H] [--port P]
```
