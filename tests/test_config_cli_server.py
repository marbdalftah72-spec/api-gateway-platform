import io
import json
import os
import tempfile
import threading
import unittest
import urllib.request
from contextlib import redirect_stdout

from api_gateway import ApiGateway, GatewayConfig, Request
from api_gateway.cli import main as cli_main
from api_gateway.config import default_config
from api_gateway.errors import ValidationError
from api_gateway.persistence import AuditLog, JsonStore, load_snapshot, save_snapshot
from api_gateway.reporting import (build_report, report_json, report_markdown,
                                   report_text)
from api_gateway.server import create_server
from api_gateway.validation import validate_config, validate_payload

EXAMPLE = os.path.join(os.path.dirname(__file__), "..", "examples", "gateway.json")


class ConfigValidationTests(unittest.TestCase):
    def test_example_config_is_valid(self):
        config = GatewayConfig.from_file(EXAMPLE)
        self.assertEqual(config.summary()["routes"], 7)
        self.assertEqual(config.summary()["upstreams"], 3)

    def test_invalid_config_reports_all_errors(self):
        errors = validate_config({
            "upstreams": [{"name": "svc", "strategy": "bogus",
                           "targets": [{"url": "ftp://x"}]}],
            "routes": [{"id": "r", "path": "no-slash", "methods": ["FETCH"],
                        "upstream": "ghost"}],
            "api_keys": [{"key": "short", "consumer": "x"}],
        })
        self.assertGreaterEqual(len(errors), 5)

    def test_duplicate_route_rejected(self):
        data = default_config().to_dict(reveal_keys=True)
        data["routes"].append(dict(data["routes"][0]))
        errors = validate_config(data)
        self.assertTrue(any("duplicate" in e for e in errors))
        with self.assertRaises(ValidationError):
            GatewayConfig.from_dict(data)

    def test_config_round_trip(self):
        config = default_config()
        clone = GatewayConfig.from_dict(config.to_dict(reveal_keys=True))
        self.assertEqual(clone.summary(), config.summary())
        masked = config.to_dict()
        self.assertIn("***", masked["api_keys"][0]["key"])

    def test_validate_payload_schema(self):
        schema = {"name": {"type": "str", "required": True, "min_length": 2},
                  "age": {"type": "int", "min": 0, "max": 150},
                  "role": {"type": "str", "enum": ["admin", "user"]}}
        self.assertEqual(validate_payload(
            {"name": "Nora", "age": 30, "role": "admin"}, schema), [])
        errors = validate_payload({"age": 999, "role": "root"}, schema)
        self.assertEqual(len(errors), 3)


class PersistenceReportingTests(unittest.TestCase):
    def test_json_store_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "sub", "store.json")
            store = JsonStore(path)
            self.assertIsNone(store.load())
            store.save({"a": [1, 2, 3]})
            self.assertEqual(store.load(), {"a": [1, 2, 3]})
            self.assertTrue(store.delete())
            self.assertFalse(store.exists())

    def test_audit_log_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "audit.jsonl")
            log = AuditLog(path)
            log.append("started", {"x": 1})
            log.append("request", {"status": 200})
            rows = AuditLog(path).read_all()
            self.assertEqual(len(rows), 2)
            self.assertEqual(len(log.by_event("request")), 1)

    def test_snapshot_round_trip(self):
        gw = ApiGateway(default_config())
        gw.handle(Request("GET", "/health"))
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "snapshot.json")
            save_snapshot(path, gw.config, gw.metrics.summary(), gw.health())
            snapshot = load_snapshot(path)
            self.assertEqual(snapshot["health"]["status"], "up")
            self.assertEqual(snapshot["metrics"]["total_requests"], 1)

    def test_reports_render(self):
        gw = ApiGateway(default_config())
        gw.handle(Request("GET", "/health"))
        report = build_report(gw.config, gw.metrics.summary(), gw.health(),
                              gw.cache.stats())
        self.assertIn("API Gateway Report", report_text(report))
        self.assertIn("| Routes |", report_markdown(report))
        parsed = json.loads(report_json(report))
        self.assertEqual(parsed["gateway"]["name"], "demo-gateway")


class CliTests(unittest.TestCase):
    def run_cli(self, argv):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = cli_main(argv)
        return code, buffer.getvalue()

    def test_cli_demo(self):
        code, out = self.run_cli(["demo", "--config", EXAMPLE])
        self.assertEqual(code, 0)
        self.assertIn("GET /health", out)
        self.assertIn("API Gateway Report", out)

    def test_cli_validate_ok_and_bad(self):
        code, out = self.run_cli(["validate", "--config", EXAMPLE])
        self.assertEqual(code, 0)
        self.assertIn("valid", out)
        with tempfile.TemporaryDirectory() as tmp:
            bad = os.path.join(tmp, "bad.json")
            with open(bad, "w") as fh:
                json.dump({"routes": [{"id": "x"}]}, fh)
            code, out = self.run_cli(["validate", "--config", bad])
            self.assertEqual(code, 1)
            self.assertIn("INVALID", out)

    def test_cli_routes_and_health(self):
        code, out = self.run_cli(["routes", "--config", EXAMPLE])
        self.assertEqual(code, 0)
        self.assertIn("get-user", out)
        code, out = self.run_cli(["health", "--config", EXAMPLE])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["status"], "up")

    def test_cli_simulate(self):
        code, out = self.run_cli(
            ["simulate", "--config", EXAMPLE, "--method", "GET",
             "--path", "/users/42", "--api-key", "demo-key-123"])
        self.assertEqual(code, 0)
        self.assertIn("HTTP 200", out)
        self.assertIn('"id": "42"', out)
        code, out = self.run_cli(
            ["simulate", "--config", EXAMPLE, "--path", "/users/42"])
        self.assertEqual(code, 1)
        self.assertIn("HTTP 401", out)

    def test_cli_report_formats(self):
        for fmt in ("text", "markdown", "json"):
            code, out = self.run_cli(
                ["report", "--config", EXAMPLE, "--format", fmt])
            self.assertEqual(code, 0, fmt)
            self.assertTrue(out.strip(), fmt)

    def test_cli_init_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "gateway.json")
            code, _ = self.run_cli(["init-config", "--output", path])
            self.assertEqual(code, 0)
            config = GatewayConfig.from_file(path)
            self.assertGreater(len(config.routes), 0)

    def test_cli_no_command_shows_help(self):
        code, out = self.run_cli([])
        self.assertEqual(code, 2)
        self.assertIn("usage", out.lower())


class ServerTests(unittest.TestCase):
    def test_real_http_round_trip(self):
        gateway = ApiGateway(GatewayConfig.from_file(EXAMPLE))
        server = create_server(gateway, host="127.0.0.1", port=0)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(
                    "http://127.0.0.1:%d/health" % port, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                body = json.loads(resp.read().decode())
                self.assertEqual(body["upstream"], "public-svc")
            req = urllib.request.Request(
                "http://127.0.0.1:%d/users/42" % port,
                headers={"X-API-Key": "demo-key-123"})
            with urllib.request.urlopen(req, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(json.loads(resp.read().decode())["params"],
                                 {"id": "42"})
            with urllib.request.urlopen(
                    "http://127.0.0.1:%d/__gateway/health" % port,
                    timeout=5) as resp:
                self.assertEqual(json.loads(resp.read().decode())["status"], "up")
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
