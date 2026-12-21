# Architecture

## Overview

The platform is a set of small, independently testable subsystems composed
by `ApiGateway`. There are no third-party dependencies; everything runs on
the Python standard library.

## Request pipeline

1. **Middleware chain** — request ID assignment, CORS preflight handling,
   security headers, body-size limit, access logging.
2. **Built-in endpoints** — `/__gateway/health`, `/__gateway/metrics`,
   `/__gateway/routes`, `/__gateway/report` are answered by the gateway
   itself and never reach an upstream.
3. **Routing** — the router matches exact paths first, then `{param}`
   segments, then trailing `/*` wildcards (specificity ordering). A path
   that matches with the wrong method yields `405`; no match yields `404`.
4. **Authentication & scopes** — `X-API-Key` or `Authorization: Bearer`
   credentials are checked for existence, enabled state, and expiry, then
   the route's required scopes are enforced (`401` / `403`).
5. **Rate limiting** — sliding-window limiter keyed by route, consumer, and
   client IP. Route limits override the gateway default; a consumer limit
   overrides both. Excess requests get `429` with `Retry-After`.
6. **Cache** — cacheable `GET` routes (`cache_ttl > 0`) are served from a
   TTL+LRU cache; responses carry `x-cache: HIT|MISS`.
7. **Circuit breaker** — one breaker per upstream. Repeated failures open
   the circuit (`503` fast-fail); after the reset timeout a half-open trial
   decides whether to close again.
8. **Load balancing** — a healthy target is picked by the upstream's
   strategy: round-robin, weighted, least-connections, seeded random, or
   IP hash.
9. **Upstream handler with retries** — the registered handler runs under a
   retry policy (retryable statuses 502/503/504, exponential backoff).
   With no handler registered, a built-in echo handler responds.
10. **Transform & observability** — hop-by-hop headers are stripped,
    security/request-id headers are added, metrics and the audit log are
    updated, and the response is returned.

## Subsystems and modules

| Module | Responsibility |
|---|---|
| `models` | Route, Upstream, Target, ApiKey, Consumer, Request, Response |
| `router` | path matching, params, wildcards, 404/405 semantics |
| `registry` | upstream registration, discovery, health marking |
| `load_balancer` | five balancing strategies |
| `auth` | API keys, bearer tokens, scopes, HMAC signing |
| `rate_limiter` | token bucket, fixed window, sliding window |
| `cache` | TTL + LRU response cache with stats |
| `circuit_breaker` | closed/open/half-open breaker + registry |
| `retry` | retry policy, exponential backoff |
| `transform` | header rules, prefix rewriting, CORS/security headers |
| `middleware` | composable middleware chain |
| `metrics` | counters, latency percentiles, Prometheus text |
| `health` | upstream/breaker health aggregation |
| `config` | configuration parsing, defaults, validation gate |
| `validation` | config and payload validators |
| `persistence` | JSON store, snapshots, audit log |
| `reporting` | text/Markdown/JSON reports |
| `gateway` | the composed pipeline (`ApiGateway.handle`) |
| `server` | real HTTP front-end on `http.server` |
| `cli` | command line interface |

## Design choices

- **Deterministic by default** — seeded randomness and injectable clocks
  make rate limiting, caching, and circuit breaking fully testable.
- **Errors carry HTTP status** — every `GatewayError` subclass knows its
  status code and machine-readable error code.
- **Never leak internals** — unexpected handler exceptions become `502`
  responses, not stack traces.
- **Embeddable** — `handle(Request) -> Response` is transport-agnostic;
  the HTTP server and CLI are thin adapters over it.
