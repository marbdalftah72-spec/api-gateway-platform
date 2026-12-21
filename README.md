# API Gateway Platform

A runnable, dependency-free API gateway platform written in pure
Python (standard library only). It models the subsystems of a
gateway — routing, authentication, rate limiting, load balancing, caching,
circuit breaking, retries, transforms, middleware, metrics, health checks,
persistence, validation, and reporting — in a form you can run, test, embed,
and extend without installing anything.

## Highlights

- **Routing** — exact paths, `{param}` segments, and `*` wildcards, with
  specificity ordering so static routes beat parameterised ones.
- **Authentication & authorisation** — API keys (`X-API-Key`), bearer tokens,
  per-route scopes, key expiry, disabled keys, and HMAC request signing.
- **Rate limiting** — token bucket, fixed window, and sliding window
  limiters, keyed per consumer / route / IP.
- **Load balancing** — round-robin, weighted, least-connections, seeded
  random, and consistent IP-hash strategies over upstream targets.
- **Resilience** — circuit breaker (closed / open / half-open) and retry
  policies with exponential backoff.
- **Caching** — TTL + LRU response cache with hit/miss statistics.
- **Transforms & middleware** — header add/remove/rename, prefix stripping,
  CORS, request IDs, security headers, and access logging.
- **Observability** — metrics collector with per-route counters, latency
  aggregates, Prometheus-style text export, health aggregation, audit log,
  and Markdown/JSON/text reports.
- **Persistence** — JSON config store, snapshots, and append-only audit logs.
- **Interfaces** — a Python API (`ApiGateway.handle(Request) -> Response`),
  a CLI, and a real HTTP server built on `http.server`.

## Quick start

```bash
cd project74-api-gateway-platform
PYTHONPATH=src python3 -m api_gateway demo
PYTHONPATH=src python3 -m api_gateway routes --config examples/gateway.json
PYTHONPATH=src python3 -m api_gateway validate --config examples/gateway.json
PYTHONPATH=src python3 -m api_gateway simulate --config examples/gateway.json \
    --method GET --path /users/42 --api-key demo-key-123
PYTHONPATH=src python3 -m api_gateway report --config examples/gateway.json
PYTHONPATH=src python3 -m api_gateway serve --config examples/gateway.json --port 8080
```

## Python API

```python
from api_gateway import ApiGateway, GatewayConfig, Request, Response

config = GatewayConfig.from_dict({
    "upstreams": [{"name": "users-svc", "targets": [{"url": "http://users:9000"}]}],
    "routes": [{"id": "get-user", "path": "/users/{id}", "methods": ["GET"],
                "upstream": "users-svc"}],
    "api_keys": [{"key": "demo-key-123", "consumer": "demo", "scopes": ["read"]}],
})
gateway = ApiGateway(config)
gateway.register_handler("users-svc",
    lambda req, route, params, target: Response.json({"id": params["id"]}))
response = gateway.handle(Request("GET", "/users/42",
                                  headers={"x-api-key": "demo-key-123"}))
print(response.status, response.body)
```

## Project layout

```
src/api_gateway/   20+ modules: models, router, auth, rate_limiter,
                   load_balancer, cache, circuit_breaker, retry, transform,
                   middleware, metrics, health, persistence, validation,
                   reporting, config, registry, gateway, cli, server, utils
tests/             unittest suite (50+ tests)
docs/              architecture, configuration, API, operations guides
examples/          sample gateway.json configuration
```

## Running tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

No third-party packages are required; Python 3.10+ is enough.

## Documentation

- [Architecture](docs/architecture.md)
- [Configuration](docs/configuration.md)
- [API reference](docs/api.md)
- [Operations](docs/operations.md)

## License

MIT — see [LICENSE](LICENSE).

## Author

Ammar, AI Engineer.

---

## 🖼️ Project Snapshot

![API Gateway Platform cover](https://capsule-render.vercel.app/api?type=waving&color=0:0f2027,50:203a43,100:2c5364&height=160&section=header&text=API%20Gateway&fontSize=38&fontColor=ffffff&animation=fadeIn)

![API Gateway Platform repository card](https://github-readme-stats.vercel.app/api/pin/?username=marbdalftah72-spec&repo=api-gateway-platform&theme=tokyonight&hide_border=true)

[🌐 Portfolio](https://marbdalftah72-spec.github.io/portfolio/) · [💼 LinkedIn](https://www.linkedin.com/in/ammar-abdelfttah-4279b0325/) · [🐙 GitHub Profile](https://github.com/marbdalftah72-spec)
