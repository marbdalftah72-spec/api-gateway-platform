# Command line interface.
#
#   python -m api_gateway demo
#   python -m api_gateway validate --config examples/gateway.json
#   python -m api_gateway routes   --config examples/gateway.json
#   python -m api_gateway simulate --config ... --method GET --path /users/42 \
#                                  --api-key demo-key-123
#   python -m api_gateway report   --config ... [--format text|markdown|json]
#   python -m api_gateway health   --config ...
#   python -m api_gateway init-config --output gateway.json
#   python -m api_gateway serve    --config ... --port 8080
import argparse
import json
import sys

from .config import GatewayConfig, default_config, load_config
from .errors import GatewayError
from .gateway import ApiGateway
from .models import Request, Response
from .persistence import JsonStore
from .reporting import report_json, report_markdown, report_text
from .server import serve
from .utils import json_dumps
from .validation import validate_config


def _demo_gateway(config):
    gateway = ApiGateway(config)

    def users_handler(request, route, params, target):
        if request.method == "POST":
            return Response.json({"created": True, "body": request.json_body()},
                                 status=201)
        if "id" in params:
            return Response.json({"id": params["id"], "name": "User %s" % params["id"],
                                  "target": target.url})
        return Response.json({"users": [{"id": "1"}, {"id": "2"}],
                              "target": target.url})

    def orders_handler(request, route, params, target):
        return Response.json({"orders": [{"id": "o-1", "total": 42}],
                              "target": target.url, "params": params})

    def public_handler(request, route, params, target):
        return Response.json({"status": "ok", "path": request.path})

    gateway.register_handler("users-svc", users_handler)
    gateway.register_handler("orders-svc", orders_handler)
    gateway.register_handler("public-svc", public_handler)
    return gateway


def cmd_demo(args):
    gateway = _demo_gateway(load_config(args.config))
    key = {"x-api-key": "demo-key-123"}
    calls = [
        Request("GET", "/health"),
        Request("GET", "/users", headers=key),
        Request("GET", "/users/42", headers=key),
        Request("GET", "/users/42"),                       # 401, no key
        Request("POST", "/users", headers=key, body='{"name":"Nora"}'),
        Request("GET", "/nope", headers=key),              # 404
        Request("GET", "/__gateway/health"),
    ]
    for request in calls:
        response = gateway.handle(request)
        print("%s %-22s -> %d %s" % (request.method, request.path,
                                     response.status,
                                     response.body.decode("utf-8", "replace")[:120]))
    print()
    print(report_text(gateway.report()))
    return 0


def cmd_validate(args):
    with open(args.config, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    errors = validate_config(data)
    if errors:
        print("INVALID configuration (%d error(s)):" % len(errors))
        for error in errors:
            print("  - %s" % error)
        return 1
    config = GatewayConfig.from_dict(data)
    print("Configuration is valid: %s" % json_dumps(config.summary()))
    return 0


def cmd_routes(args):
    config = load_config(args.config)
    print("%-16s %-8s %-28s %-16s %s" % ("ID", "METHODS", "PATH", "UPSTREAM", "AUTH"))
    for route in config.routes:
        print("%-16s %-8s %-28s %-16s %s"
              % (route.id, ",".join(route.methods), route.path, route.upstream,
                 "scopes:" + ",".join(route.scopes) if route.auth_required else "public"))
    return 0


def cmd_simulate(args):
    gateway = _demo_gateway(load_config(args.config))
    headers = {}
    if args.api_key:
        headers["x-api-key"] = args.api_key
    for item in args.header or []:
        if ":" in item:
            name, value = item.split(":", 1)
            headers[name.strip()] = value.strip()
    request = Request(args.method, args.path, headers=headers,
                      body=args.body or b"", client_ip=args.client_ip)
    response = gateway.handle(request)
    print("HTTP %d" % response.status)
    for name, value in sorted(response.headers.items()):
        print("%s: %s" % (name, value))
    print()
    print(response.body.decode("utf-8", "replace"))
    return 0 if response.status < 400 else 1


def cmd_report(args):
    gateway = _demo_gateway(load_config(args.config))
    # generate a little traffic so the report is meaningful
    key = {"x-api-key": "demo-key-123"}
    for path in ("/health", "/users", "/users/7"):
        gateway.handle(Request("GET", path, headers=key))
    report = gateway.report()
    if args.format == "json":
        print(report_json(report))
    elif args.format == "markdown":
        print(report_markdown(report))
    else:
        print(report_text(report))
    return 0


def cmd_health(args):
    gateway = _demo_gateway(load_config(args.config))
    print(json_dumps(gateway.health(), indent=2))
    return 0 if gateway.health()["status"] in ("up", "degraded") else 1


def cmd_init_config(args):
    config = default_config()
    JsonStore(args.output).save(config.to_dict(reveal_keys=True))
    print("Wrote starter configuration to %s" % args.output)
    return 0


def cmd_serve(args):
    gateway = _demo_gateway(load_config(args.config))
    serve(gateway, host=args.host, port=args.port)
    return 0


def build_parser():
    parser = argparse.ArgumentParser(prog="api-gateway",
                                     description="API Gateway Platform CLI")
    sub = parser.add_subparsers(dest="command")

    def add_config(p):
        p.add_argument("--config", default=None, help="path to gateway JSON config")

    p = sub.add_parser("demo", help="run a scripted demo against the gateway")
    add_config(p); p.set_defaults(func=cmd_demo)

    p = sub.add_parser("validate", help="validate a configuration file")
    p.add_argument("--config", required=True); p.set_defaults(func=cmd_validate)

    p = sub.add_parser("routes", help="list configured routes")
    add_config(p); p.set_defaults(func=cmd_routes)

    p = sub.add_parser("simulate", help="simulate one request through the gateway")
    add_config(p)
    p.add_argument("--method", default="GET")
    p.add_argument("--path", default="/health")
    p.add_argument("--api-key", default=None)
    p.add_argument("--body", default=None)
    p.add_argument("--client-ip", default="127.0.0.1")
    p.add_argument("--header", action="append", default=[])
    p.set_defaults(func=cmd_simulate)

    p = sub.add_parser("report", help="print a gateway report")
    add_config(p)
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("health", help="print aggregated health as JSON")
    add_config(p); p.set_defaults(func=cmd_health)

    p = sub.add_parser("init-config", help="write a starter configuration")
    p.add_argument("--output", default="gateway.json")
    p.set_defaults(func=cmd_init_config)

    p = sub.add_parser("serve", help="serve the gateway over real HTTP")
    add_config(p)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8080)
    p.set_defaults(func=cmd_serve)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 2
    try:
        return args.func(args)
    except GatewayError as err:
        print("error: %s" % err.message, file=sys.stderr)
        for detail in getattr(err, "errors", []):
            print("  - %s" % detail, file=sys.stderr)
        return 1
    except FileNotFoundError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
