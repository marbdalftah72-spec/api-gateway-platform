# Middleware chain: each middleware wraps the next handler.
import time

from .models import Response
from .transform import cors_headers, security_headers
from .utils import generate_id


class Middleware:
    name = "middleware"

    def __call__(self, request, next_handler):
        return next_handler(request)


class RequestIdMiddleware(Middleware):
    name = "request_id"

    def __call__(self, request, next_handler):
        if not request.request_id:
            request.request_id = generate_id("req")
        response = next_handler(request)
        response.headers["x-request-id"] = request.request_id
        return response


class CorsMiddleware(Middleware):
    name = "cors"

    def __init__(self, origin="*"):
        self.origin = origin

    def __call__(self, request, next_handler):
        if request.method == "OPTIONS":
            return Response(status=204, headers=cors_headers(self.origin), body=b"")
        response = next_handler(request)
        response.headers.update(cors_headers(self.origin))
        return response


class SecurityHeadersMiddleware(Middleware):
    name = "security_headers"

    def __call__(self, request, next_handler):
        response = next_handler(request)
        for name, value in security_headers().items():
            response.headers.setdefault(name, value)
        return response


class LoggingMiddleware(Middleware):
    name = "logging"

    def __init__(self, sink=None):
        self.records = []
        self.sink = sink

    def __call__(self, request, next_handler):
        started = time.time()
        response = next_handler(request)
        record = {"request_id": request.request_id, "method": request.method,
                  "path": request.path, "status": response.status,
                  "consumer": request.consumer,
                  "latency_ms": round((time.time() - started) * 1000, 3)}
        self.records.append(record)
        if self.sink is not None:
            self.sink(record)
        return response


class BodySizeLimitMiddleware(Middleware):
    name = "body_size_limit"

    def __init__(self, max_bytes=1024 * 1024):
        self.max_bytes = int(max_bytes)

    def __call__(self, request, next_handler):
        if len(request.body or b"") > self.max_bytes:
            return Response.json(
                {"error": {"code": "payload_too_large",
                           "message": "body exceeds %d bytes" % self.max_bytes,
                           "status": 413}}, status=413)
        return next_handler(request)


def build_chain(middlewares, final_handler):
    handler = final_handler
    for middleware in reversed(list(middlewares)):
        nxt = handler
        handler = (lambda mw, n: lambda req: mw(req, n))(middleware, nxt)
    return handler


def default_middlewares(max_body_bytes=1024 * 1024):
    return [RequestIdMiddleware(), CorsMiddleware(),
            SecurityHeadersMiddleware(),
            BodySizeLimitMiddleware(max_body_bytes),
            LoggingMiddleware()]
