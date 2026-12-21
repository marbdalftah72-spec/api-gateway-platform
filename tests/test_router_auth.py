import time
import unittest

from api_gateway.auth import Authenticator, sign_request, verify_signature
from api_gateway.errors import (AuthError, ForbiddenError,
                                MethodNotAllowedError, NotFoundError)
from api_gateway.models import ApiKey, Request, Route
from api_gateway.router import Router, match_pattern
from api_gateway.utils import normalize_path, parse_query, percentile, slugify


def make_router():
    return Router([
        Route("list", "/users", "svc", methods=["GET"]),
        Route("get", "/users/{id}", "svc", methods=["GET"]),
        Route("me", "/users/me", "svc", methods=["GET"]),
        Route("assets", "/assets/*", "svc", methods=["GET"]),
        Route("create", "/users", "svc", methods=["POST"]),
        Route("off", "/off", "svc", methods=["GET"], enabled=False),
    ])


class RouterTests(unittest.TestCase):
    def test_exact_match(self):
        route, params = make_router().match("GET", "/users")
        self.assertEqual(route.id, "list")
        self.assertEqual(params, {})

    def test_param_match(self):
        route, params = make_router().match("GET", "/users/42")
        self.assertEqual(route.id, "get")
        self.assertEqual(params, {"id": "42"})

    def test_static_beats_param(self):
        route, _ = make_router().match("GET", "/users/me")
        self.assertEqual(route.id, "me")

    def test_wildcard_match(self):
        route, params = make_router().match("GET", "/assets/css/site.css")
        self.assertEqual(route.id, "assets")
        self.assertEqual(params["*"], "css/site.css")

    def test_method_selects_route(self):
        route, _ = make_router().match("POST", "/users")
        self.assertEqual(route.id, "create")

    def test_not_found(self):
        with self.assertRaises(NotFoundError):
            make_router().match("GET", "/nope")

    def test_method_not_allowed(self):
        with self.assertRaises(MethodNotAllowedError):
            make_router().match("DELETE", "/users")

    def test_disabled_route_not_matched(self):
        with self.assertRaises(NotFoundError):
            make_router().match("GET", "/off")

    def test_trailing_slash_normalised(self):
        route, _ = make_router().match("GET", "/users/")
        self.assertEqual(route.id, "list")

    def test_add_remove_get(self):
        router = make_router()
        router.add(Route("new", "/new", "svc"))
        self.assertEqual(router.get("new").path, "/new")
        self.assertTrue(router.remove("new"))
        self.assertFalse(router.remove("new"))
        self.assertIsNone(router.get("new"))

    def test_match_pattern_rejects_extra_segments(self):
        self.assertIsNone(match_pattern("/a/{id}", "/a/1/b"))
        self.assertEqual(match_pattern("/a/{id}", "/a/1"), {"id": "1"})

    def test_try_match(self):
        route, params = make_router().try_match("GET", "/missing")
        self.assertIsNone(route)
        self.assertEqual(params, {})


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.auth = Authenticator([
            ApiKey("secret-key-1", "alice", scopes=["read", "write"]),
            ApiKey("readonly-key", "bob", scopes=["read"]),
            ApiKey("disabled-key", "carol", scopes=["read"], enabled=False),
            ApiKey("expired-key", "dave", scopes=["read"],
                   expires_at=time.time() - 10),
        ])

    def test_api_key_header(self):
        req = Request("GET", "/x", headers={"X-API-Key": "secret-key-1"})
        key = self.auth.authenticate(req, ["write"])
        self.assertEqual(key.consumer, "alice")
        self.assertEqual(req.consumer, "alice")

    def test_bearer_token(self):
        req = Request("GET", "/x", headers={"Authorization": "Bearer readonly-key"})
        self.assertEqual(self.auth.authenticate(req).consumer, "bob")

    def test_missing_key(self):
        with self.assertRaises(AuthError):
            self.auth.authenticate(Request("GET", "/x"))

    def test_invalid_key(self):
        req = Request("GET", "/x", headers={"x-api-key": "wrong-key-123"})
        with self.assertRaises(AuthError):
            self.auth.authenticate(req)

    def test_disabled_key(self):
        req = Request("GET", "/x", headers={"x-api-key": "disabled-key"})
        with self.assertRaises(AuthError):
            self.auth.authenticate(req)

    def test_expired_key(self):
        req = Request("GET", "/x", headers={"x-api-key": "expired-key"})
        with self.assertRaises(AuthError):
            self.auth.authenticate(req)

    def test_missing_scope_forbidden(self):
        req = Request("GET", "/x", headers={"x-api-key": "readonly-key"})
        with self.assertRaises(ForbiddenError):
            self.auth.authenticate(req, ["write"])

    def test_revoke_and_list_masks_keys(self):
        self.assertTrue(self.auth.revoke("secret-key-1"))
        listed = self.auth.list_keys()
        self.assertTrue(all("***" in row["key"] for row in listed))

    def test_hmac_sign_and_verify(self):
        headers = sign_request("topsecret", "POST", "/pay", b"{}",
                               timestamp=1000)
        self.assertTrue(verify_signature(
            "topsecret", "POST", "/pay", b"{}", headers["x-timestamp"],
            headers["x-signature"], clock=lambda: 1000))
        self.assertFalse(verify_signature(
            "topsecret", "POST", "/pay", b"tampered", headers["x-timestamp"],
            headers["x-signature"], clock=lambda: 1000))
        self.assertFalse(verify_signature(
            "topsecret", "POST", "/pay", b"{}", headers["x-timestamp"],
            headers["x-signature"], clock=lambda: 99999))


class UtilsTests(unittest.TestCase):
    def test_normalize_path(self):
        self.assertEqual(normalize_path("users//42/"), "/users/42")
        self.assertEqual(normalize_path(""), "/")
        self.assertEqual(normalize_path("/a?x=1"), "/a")

    def test_parse_query_multi(self):
        self.assertEqual(parse_query("/a?x=1&x=2&y=3"), {"x": ["1", "2"], "y": "3"})

    def test_percentile_and_slugify(self):
        self.assertEqual(percentile([1, 2, 3, 4], 50), 2.5)
        self.assertEqual(percentile([], 95), 0.0)
        self.assertEqual(slugify("Hello World!"), "hello-world")


if __name__ == "__main__":
    unittest.main()
