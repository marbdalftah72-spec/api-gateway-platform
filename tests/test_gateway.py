import unittest

from api_gateway import ApiGateway, GatewayConfig, Request, Response
from api_gateway.config import default_config

KEY = {"x-api-key": "demo-key-123"}
READONLY = {"x-api-key": "readonly-key"}


def make_gateway(extra_settings=None, routes_extra=None):
    data = {
        "settings": {"name": "test-gw", "default_rate_limit": 1000},
        "upstreams": [
            {"name": "users-svc", "targets": [{"url": "http://u1:9000"},
                                              {"url": "http://u2:9000"}]},
            {"name": "public-svc", "targets": [{"url": "http://p:9002"}]},
        ],
        "routes": [
            {"id": "health", "path": "/health", "methods": ["GET"],
             "upstream": "public-svc", "auth_required": False},
            {"id": "list-users", "path": "/users", "methods": ["GET"],
             "upstream": "users-svc", "scopes": ["read"], "cache_ttl": 60},
            {"id": "get-user", "path": "/users/{id}", "methods": ["GET"],
             "upstream": "users-svc", "scopes": ["read"]},
            {"id": "create-user", "path": "/users", "methods": ["POST"],
             "upstream": "users-svc", "scopes": ["write"]},
            {"id": "limited", "path": "/limited", "methods": ["GET"],
             "upstream": "users-svc", "scopes": ["read"], "rate_limit": 2},
            {"id": "assets", "path": "/assets/*", "methods": ["GET"],
             "upstream": "public-svc", "auth_required": False},
        ] + (routes_extra or []),
        "api_keys": [
            {"key": "demo-key-123", "consumer": "demo", "scopes": ["read", "write"]},
            {"key": "readonly-key", "consumer": "reader", "scopes": ["read"]},
        ],
        "consumers": [{"name": "demo", "tier": "pro"}],
    }
    if extra_settings:
        data["settings"].update(extra_settings)
    gateway = ApiGateway(GatewayConfig.from_dict(data))
    calls = {"users": 0}

    def users(request, route, params, target):
        calls["users"] += 1
        if request.method == "POST":
            return Response.json({"created": request.json_body()}, status=201)
        if "id" in params:
            return {"id": params["id"], "target": target.url}
        return {"users": ["1", "2"], "calls": calls["users"]}

    gateway.register_handler("users-svc", users)
    gateway.register_handler(
        "public-svc",
        lambda req, route, params, target: Response.json(
            {"status": "ok", "path": req.path, "params": params}))
    gateway.test_calls = calls
    return gateway


class GatewayPipelineTests(unittest.TestCase):
    def test_public_route_no_auth(self):
        resp = make_gateway().handle(Request("GET", "/health"))
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.json_body()["status"], "ok")

    def test_authenticated_route_with_params(self):
        resp = make_gateway().handle(Request("GET", "/users/42", headers=KEY))
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.json_body()["id"], "42")
        self.assertEqual(resp.headers["x-gateway-route"], "get-user")
        self.assertIn(resp.headers["x-upstream-target"],
                      ("http://u1:9000", "http://u2:9000"))

    def test_missing_key_401(self):
        resp = make_gateway().handle(Request("GET", "/users/42"))
        self.assertEqual(resp.status, 401)
        self.assertEqual(resp.json_body()["error"]["code"], "unauthorized")

    def test_insufficient_scope_403(self):
        resp = make_gateway().handle(
            Request("POST", "/users", headers=READONLY, body=b"{}"))
        self.assertEqual(resp.status, 403)

    def test_create_user_201(self):
        resp = make_gateway().handle(
            Request("POST", "/users", headers=KEY, body=b'{"name":"Nora"}'))
        self.assertEqual(resp.status, 201)
        self.assertEqual(resp.json_body()["created"], {"name": "Nora"})

    def test_not_found_404_and_405(self):
        gw = make_gateway()
        self.assertEqual(gw.handle(Request("GET", "/nope", headers=KEY)).status, 404)
        self.assertEqual(
            gw.handle(Request("DELETE", "/users", headers=KEY)).status, 405)

    def test_rate_limit_429_with_retry_after(self):
        gw = make_gateway()
        statuses = [gw.handle(Request("GET", "/limited", headers=KEY)).status
                    for _ in range(3)]
        self.assertEqual(statuses, [200, 200, 429])
        resp = gw.handle(Request("GET", "/limited", headers=KEY))
        self.assertIn("retry-after", resp.headers)

    def test_cache_hit_avoids_upstream(self):
        gw = make_gateway()
        first = gw.handle(Request("GET", "/users", headers=KEY))
        second = gw.handle(Request("GET", "/users", headers=KEY))
        self.assertEqual(first.headers.get("x-cache"), "MISS")
        self.assertEqual(second.headers.get("x-cache"), "HIT")
        self.assertEqual(gw.test_calls["users"], 1)

    def test_wildcard_route(self):
        resp = make_gateway().handle(Request("GET", "/assets/a/b.css"))
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.json_body()["params"]["*"], "a/b.css")

    def test_cors_preflight_and_security_headers(self):
        gw = make_gateway()
        preflight = gw.handle(Request("OPTIONS", "/users"))
        self.assertEqual(preflight.status, 204)
        resp = gw.handle(Request("GET", "/health"))
        self.assertEqual(resp.headers["x-content-type-options"], "nosniff")
        self.assertIn("x-request-id", resp.headers)
        self.assertIn("access-control-allow-origin", resp.headers)

    def test_body_too_large_413(self):
        gw = make_gateway(extra_settings={"max_body_bytes": 4})
        resp = gw.handle(Request("POST", "/users", headers=KEY, body=b"12345"))
        self.assertEqual(resp.status, 413)

    def test_builtin_endpoints(self):
        gw = make_gateway()
        gw.handle(Request("GET", "/health"))
        health = gw.handle(Request("GET", "/__gateway/health"))
        self.assertEqual(health.json_body()["status"], "up")
        metrics = gw.handle(Request("GET", "/__gateway/metrics"))
        self.assertGreaterEqual(metrics.json_body()["total_requests"], 1)
        prom = gw.handle(Request("GET", "/__gateway/metrics",
                                 headers={"accept": "text/plain"}))
        self.assertIn("gateway_requests_total", prom.body.decode())
        routes = gw.handle(Request("GET", "/__gateway/routes"))
        self.assertTrue(any(r["id"] == "get-user"
                            for r in routes.json_body()["routes"]))

    def test_upstream_exception_becomes_502(self):
        gw = make_gateway(extra_settings={"retry_max_attempts": 1})
        gw.register_handler("users-svc",
                            lambda *a: (_ for _ in ()).throw(RuntimeError("down")))
        resp = gw.handle(Request("GET", "/users/1", headers=KEY))
        self.assertEqual(resp.status, 502)

    def test_circuit_breaker_opens_to_503(self):
        gw = make_gateway(extra_settings={"retry_max_attempts": 1,
                                          "circuit_failure_threshold": 2})
        gw.register_handler("users-svc",
                            lambda *a: (_ for _ in ()).throw(RuntimeError("down")))
        self.assertEqual(gw.handle(Request("GET", "/users/1", headers=KEY)).status, 502)
        self.assertEqual(gw.handle(Request("GET", "/users/1", headers=KEY)).status, 502)
        self.assertEqual(gw.handle(Request("GET", "/users/1", headers=KEY)).status, 503)

    def test_retry_recovers_flaky_upstream(self):
        gw = make_gateway()
        attempts = {"n": 0}

        def flaky(request, route, params, target):
            attempts["n"] += 1
            if attempts["n"] < 3:
                return Response.json({"error": "busy"}, status=503)
            return Response.json({"ok": True})

        gw.register_handler("users-svc", flaky)
        resp = gw.handle(Request("GET", "/users/9", headers=KEY))
        self.assertEqual(resp.status, 200)
        self.assertEqual(attempts["n"], 3)

    def test_metrics_and_report_after_traffic(self):
        gw = make_gateway()
        gw.handle(Request("GET", "/health"))
        gw.handle(Request("GET", "/users/1", headers=KEY))
        gw.handle(Request("GET", "/missing", headers=KEY))
        summary = gw.metrics.summary()
        self.assertEqual(summary["total_requests"], 3)
        self.assertEqual(summary["by_status"].get("404"), 1)
        report = gw.report()
        self.assertEqual(report["gateway"]["routes"], 6)
        self.assertEqual(report["health"]["status"], "up")

    def test_runtime_registration(self):
        gw = make_gateway()
        gw.add_upstream({"name": "extra-svc",
                         "targets": [{"url": "http://e:9003"}]})
        gw.add_route({"id": "extra", "path": "/extra", "methods": ["GET"],
                      "upstream": "extra-svc", "auth_required": False})
        gw.add_api_key({"key": "new-key-12345", "consumer": "newbie",
                        "scopes": ["read"]})
        resp = gw.handle(Request("GET", "/extra"))
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.json_body()["upstream"], "extra-svc")  # echo handler

    def test_strip_prefix(self):
        gw = make_gateway(routes_extra=[
            {"id": "v1-user", "path": "/api/users/{id}", "methods": ["GET"],
             "upstream": "users-svc", "scopes": ["read"],
             "strip_prefix": "/api"}])
        resp = gw.handle(Request("GET", "/api/users/5", headers=KEY))
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.json_body()["id"], "5")

    def test_default_config_gateway(self):
        gw = ApiGateway(default_config())
        resp = gw.handle(Request("GET", "/users/3", headers=KEY))
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.json_body()["params"], {"id": "3"})

    def test_verb_helpers_and_dict_request(self):
        gw = make_gateway()
        self.assertEqual(gw.get("/health").status, 200)
        resp = gw.handle({"method": "GET", "path": "/health"})
        self.assertEqual(resp.status, 200)


if __name__ == "__main__":
    unittest.main()
