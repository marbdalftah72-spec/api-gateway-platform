# Core gateway pipeline.
#
# Request flow:
#   middleware chain -> route match -> auth/scopes -> rate limit ->
#   cache lookup -> circuit breaker -> load balancer -> upstream handler
#   (with retries) -> transform -> cache store -> metrics/audit.
import time

from .auth import Authenticator
from .cache import ResponseCache
from .circuit_breaker import CircuitBreakerRegistry
from .config import GatewayConfig, default_config
from .errors import GatewayError, RateLimitError, UpstreamError
from .health import HealthChecker
from .load_balancer import LoadBalancer
from .metrics import MetricsCollector
from .middleware import LoggingMiddleware, build_chain, default_middlewares
from .models import Request, Response
from .persistence import AuditLog
from .rate_limiter import RateLimiter
from .registry import ServiceRegistry
from .reporting import build_report
from .retry import RetryPolicy
from .router import Router
from .transform import Transformer


def _coerce_response(result):
    if isinstance(result, Response):
        return result
    if isinstance(result, dict):
        status = int(result.pop("_status", 200)) if "_status" in result else 200
        return Response.json(result, status=status)
    if isinstance(result, (list, tuple)):
        return Response.json(list(result))
    if isinstance(result, (str, bytes)):
        return Response.text(result.decode() if isinstance(result, bytes) else result)
    if result is None:
        return Response(status=204, body=b"")
    return Response.json({"result": str(result)})


class ApiGateway:
    def __init__(self, config=None, handlers=None, audit_path=None):
        self.config = config or default_config()
        if isinstance(self.config, dict):
            self.config = GatewayConfig.from_dict(self.config)
        self.router = Router(self.config.routes)
        self.registry = ServiceRegistry(self.config.upstreams)
        self.auth = Authenticator(self.config.api_keys)
        self.rate_limiter = RateLimiter()
        self.load_balancer = LoadBalancer(seed=42)
        self.cache = ResponseCache(
            max_entries=int(self.config.setting("cache_max_entries", 512)))
        self.breakers = CircuitBreakerRegistry(
            failure_threshold=int(self.config.setting("circuit_failure_threshold", 5)),
            reset_timeout=float(self.config.setting("circuit_reset_timeout", 30.0)))
        self.retry = RetryPolicy(
            max_attempts=int(self.config.setting("retry_max_attempts", 3)),
            base_delay=0.01)
        self.metrics = MetricsCollector()
        self.transformer = Transformer()
        self.health_checker = HealthChecker(self.registry, self.breakers)
        self.audit = AuditLog(audit_path)
        self.handlers = {}
        for name, handler in (handlers or {}).items():
            self.register_handler(name, handler)
        self.middlewares = default_middlewares(
            int(self.config.setting("max_body_bytes", 1024 * 1024)))
        self._chain = build_chain(self.middlewares, self._dispatch)
        self.audit.append("gateway_started", self.config.summary())

    # -- registration -----------------------------------------------------
    def register_handler(self, upstream_name, handler):
        self.handlers[upstream_name] = handler
        return handler

    def add_route(self, route):
        from .models import Route
        if isinstance(route, dict):
            route = Route.from_dict(route)
        self.config.routes.append(route)
        self.router.add(route)
        self.audit.append("route_added", {"id": route.id, "path": route.path})
        return route

    def add_upstream(self, upstream):
        upstream = self.registry.register(upstream)
        if upstream not in self.config.upstreams:
            self.config.upstreams.append(upstream)
        self.audit.append("upstream_added", {"name": upstream.name})
        return upstream

    def add_api_key(self, key):
        key = self.auth.add_key(key)
        self.config.api_keys.append(key)
        self.audit.append("api_key_added", {"consumer": key.consumer})
        return key

    # -- built-in endpoints ------------------------------------------------
    def _builtin(self, request):
        if request.path == "/__gateway/health":
            return Response.json(self.health())
        if request.path == "/__gateway/metrics":
            if "text/plain" in request.header("accept", ""):
                return Response.text(self.metrics.prometheus_text())
            return Response.json(self.metrics.summary())
        if request.path == "/__gateway/routes":
            return Response.json({"routes": [r.to_dict() for r in self.router.list()]})
        if request.path == "/__gateway/report":
            return Response.json(self.report())
        return None

    # -- main entry point --------------------------------------------------
    def handle(self, request):
        if isinstance(request, dict):
            request = Request(**request)
        started = time.time()
        route_id = "unmatched"
        cache_hit = False
        try:
            response = self._chain(request)
        except GatewayError as err:
            response = Response.error(err)
            if isinstance(err, RateLimitError):
                response.headers["retry-after"] = str(int(err.retry_after) or 1)
        except Exception as exc:  # never leak a stack trace to callers
            response = Response.error(UpstreamError("internal gateway error: %s" % exc))
        route_id = response.headers.get("x-gateway-route", getattr(request, "_route_id", route_id))
        cache_hit = response.headers.get("x-cache") == "HIT"
        latency_ms = (time.time() - started) * 1000
        self.metrics.record(route_id, request.method, response.status,
                            latency_ms, consumer=request.consumer,
                            cache_hit=cache_hit)
        response.headers.setdefault("x-gateway", str(self.config.setting("name")))
        return response

    def _dispatch(self, request):
        builtin = self._builtin(request)
        if builtin is not None:
            builtin.headers["x-gateway-route"] = "builtin"
            return builtin
        route, params = self.router.match(request.method, request.path)
        request._route_id = route.id

        if route.auth_required:
            self.auth.authenticate(request, required_scopes=route.scopes)

        limit = route.rate_limit or int(self.config.setting("default_rate_limit", 0))
        consumer = self.config.consumer(request.consumer) if request.consumer else None
        if consumer is not None and consumer.rate_limit:
            limit = consumer.rate_limit
        window = route.rate_window or float(
            self.config.setting("default_rate_window", 60.0))
        rate_key = "%s:%s:%s" % (route.id, request.consumer or "anonymous",
                                 request.client_ip)
        rate = self.rate_limiter.enforce(rate_key, limit, window)

        cache_enabled = bool(self.config.setting("cache_enabled", True))
        cache_key = request.cache_key()
        if cache_enabled and route.cache_ttl > 0 and request.method == "GET":
            cached = self.cache.get(cache_key)
            if cached is not None:
                cached.headers["x-cache"] = "HIT"
                cached.headers["x-gateway-route"] = route.id
                return cached

        upstream = self.registry.get(route.upstream)
        breaker = self.breakers.get(route.upstream)
        original_path = request.path
        self.transformer.transform_request(request, route)

        def attempt():
            target = self.load_balancer.pick(upstream, client_ip=request.client_ip)
            try:
                handler = self.handlers.get(route.upstream) or self._echo_handler
                result = handler(request, route, params, target)
                response = _coerce_response(result)
                response.headers["x-upstream"] = route.upstream
                response.headers["x-upstream-target"] = target.url
                return response
            finally:
                self.load_balancer.release(target)

        try:
            response = breaker.call(
                lambda: self.retry.execute(attempt, sleep=lambda _s: None))
        except GatewayError:
            request.path = original_path
            raise
        except Exception as exc:
            request.path = original_path
            raise UpstreamError("upstream %s failed: %s" % (route.upstream, exc))
        request.path = original_path

        self.transformer.transform_response(response, request)
        response.headers["x-gateway-route"] = route.id
        response.headers["x-rate-limit-remaining"] = str(rate["remaining"])
        if cache_enabled and route.cache_ttl > 0 and request.method == "GET" \
                and response.is_success:
            self.cache.set(cache_key, response, ttl=route.cache_ttl)
            response.headers["x-cache"] = "MISS"
        self.audit.append("request", {"route": route.id, "method": request.method,
                                      "path": original_path,
                                      "status": response.status,
                                      "consumer": request.consumer})
        return response

    @staticmethod
    def _echo_handler(request, route, params, target):
        return Response.json({
            "upstream": route.upstream, "target": target.url,
            "method": request.method, "path": request.path,
            "params": params, "query": request.query,
            "consumer": request.consumer})

    # -- introspection ------------------------------------------------------
    def health(self):
        return self.health_checker.check_all()

    def report(self):
        return build_report(self.config, self.metrics.summary(), self.health(),
                            self.cache.stats())

    def logging_records(self):
        for mw in self.middlewares:
            if isinstance(mw, LoggingMiddleware):
                return list(mw.records)
        return []

    # convenience verb helpers
    def get(self, path, **kwargs):
        return self.handle(Request("GET", path, **kwargs))

    def post(self, path, **kwargs):
        return self.handle(Request("POST", path, **kwargs))

    def put(self, path, **kwargs):
        return self.handle(Request("PUT", path, **kwargs))

    def delete(self, path, **kwargs):
        return self.handle(Request("DELETE", path, **kwargs))
