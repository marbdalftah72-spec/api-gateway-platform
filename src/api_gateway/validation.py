# Configuration and payload validation. Validators return lists of human
# readable error strings; empty means valid. They never raise on bad input.
import re

from .models import HTTP_METHODS

STRATEGIES = ("round_robin", "weighted", "least_connections", "random", "ip_hash")
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def validate_route(data, upstream_names=None):
    errors = []
    if not isinstance(data, dict):
        return ["route must be an object"]
    for field_name in ("id", "path", "upstream"):
        if not data.get(field_name):
            errors.append("route missing required field: %s" % field_name)
    path = data.get("path", "")
    if path and not str(path).startswith("/"):
        errors.append("route %s: path must start with /" % data.get("id"))
    if "*" in str(path) and not str(path).endswith("/*") and str(path) != "/*":
        errors.append("route %s: wildcard must be a trailing /*" % data.get("id"))
    for method in data.get("methods", ["GET"]):
        if str(method).upper() not in HTTP_METHODS:
            errors.append("route %s: unknown method %s" % (data.get("id"), method))
    if upstream_names is not None and data.get("upstream") not in upstream_names:
        errors.append("route %s: unknown upstream %s"
                      % (data.get("id"), data.get("upstream")))
    if int(data.get("rate_limit", 0) or 0) < 0:
        errors.append("route %s: rate_limit must be >= 0" % data.get("id"))
    if float(data.get("cache_ttl", 0) or 0) < 0:
        errors.append("route %s: cache_ttl must be >= 0" % data.get("id"))
    if float(data.get("timeout", 30) or 30) <= 0:
        errors.append("route %s: timeout must be > 0" % data.get("id"))
    return errors


def validate_upstream(data):
    errors = []
    if not isinstance(data, dict):
        return ["upstream must be an object"]
    name = data.get("name", "")
    if not name:
        errors.append("upstream missing required field: name")
    elif not _NAME_RE.match(str(name)):
        errors.append("upstream name %r has invalid characters" % name)
    if data.get("strategy", "round_robin") not in STRATEGIES:
        errors.append("upstream %s: unknown strategy %s"
                      % (name, data.get("strategy")))
    targets = data.get("targets", [])
    if not targets:
        errors.append("upstream %s: at least one target is required" % name)
    for target in targets:
        url = target if isinstance(target, str) else target.get("url", "")
        if not str(url).startswith(("http://", "https://")):
            errors.append("upstream %s: target url must start with http(s):// : %s"
                          % (name, url))
        if isinstance(target, dict) and int(target.get("weight", 1)) < 1:
            errors.append("upstream %s: target weight must be >= 1" % name)
    return errors


def validate_api_key(data):
    errors = []
    if not isinstance(data, dict):
        return ["api_key must be an object"]
    if not data.get("key"):
        errors.append("api_key missing required field: key")
    elif len(str(data["key"])) < 8:
        errors.append("api_key for %s is too short (min 8 chars)"
                      % data.get("consumer"))
    if not data.get("consumer"):
        errors.append("api_key missing required field: consumer")
    return errors


def validate_config(data):
    errors = []
    if not isinstance(data, dict):
        return ["config must be a JSON object"]
    upstreams = data.get("upstreams", [])
    routes = data.get("routes", [])
    keys = data.get("api_keys", [])
    upstream_names = [u.get("name") for u in upstreams if isinstance(u, dict)]
    if len(upstream_names) != len(set(upstream_names)):
        errors.append("duplicate upstream names")
    route_ids = [r.get("id") for r in routes if isinstance(r, dict)]
    if len(route_ids) != len(set(route_ids)):
        errors.append("duplicate route ids")
    seen_paths = {}
    for route in routes:
        if isinstance(route, dict):
            for method in route.get("methods", ["GET"]):
                key = (str(method).upper(), route.get("path"))
                if key in seen_paths:
                    errors.append("duplicate route for %s %s" % key)
                seen_paths[key] = route.get("id")
    for upstream in upstreams:
        errors.extend(validate_upstream(upstream))
    for route in routes:
        errors.extend(validate_route(route, set(upstream_names)))
    for key in keys:
        errors.extend(validate_api_key(key))
    settings = data.get("settings", {})
    if isinstance(settings, dict):
        if int(settings.get("default_rate_limit", 0) or 0) < 0:
            errors.append("settings.default_rate_limit must be >= 0")
    else:
        errors.append("settings must be an object")
    return errors


def validate_payload(data, schema):
    # schema: {field: {"type": "str"|"int"|"float"|"bool"|"list"|"dict",
    #                  "required": bool, "min": n, "max": n, "enum": [...]}}
    errors = []
    types = {"str": str, "int": int, "float": (int, float), "bool": bool,
             "list": list, "dict": dict}
    if not isinstance(data, dict):
        return ["payload must be an object"]
    for field_name, rule in schema.items():
        if field_name not in data or data[field_name] is None:
            if rule.get("required"):
                errors.append("missing required field: %s" % field_name)
            continue
        value = data[field_name]
        expected = types.get(rule.get("type", "str"))
        if expected and not isinstance(value, expected):
            errors.append("field %s must be %s" % (field_name, rule.get("type")))
            continue
        if rule.get("type") == "int" and isinstance(value, bool):
            errors.append("field %s must be int" % field_name)
        if "min" in rule and isinstance(value, (int, float)) and value < rule["min"]:
            errors.append("field %s below minimum %s" % (field_name, rule["min"]))
        if "max" in rule and isinstance(value, (int, float)) and value > rule["max"]:
            errors.append("field %s above maximum %s" % (field_name, rule["max"]))
        if "enum" in rule and value not in rule["enum"]:
            errors.append("field %s must be one of %s" % (field_name, rule["enum"]))
        if "min_length" in rule and hasattr(value, "__len__") \
                and len(value) < rule["min_length"]:
            errors.append("field %s too short" % field_name)
    return errors
