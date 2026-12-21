# Request/response transforms: headers, path rewriting, CORS.
from .utils import normalize_headers, normalize_path

HOP_BY_HOP = ("connection", "keep-alive", "proxy-authenticate",
              "proxy-authorization", "te", "trailers", "transfer-encoding",
              "upgrade", "host", "content-length")


def strip_hop_by_hop(headers):
    return {k: v for k, v in normalize_headers(headers).items()
            if k not in HOP_BY_HOP}


def apply_header_rules(headers, add=None, remove=None, rename=None):
    result = normalize_headers(headers)
    for old, new in (rename or {}).items():
        if old.lower() in result:
            result[new.lower()] = result.pop(old.lower())
    for name in remove or []:
        result.pop(name.lower(), None)
    for name, value in (add or {}).items():
        result[name.lower()] = str(value)
    return result


def rewrite_path(path, strip_prefix="", add_prefix=""):
    path = normalize_path(path)
    if strip_prefix and path.startswith(strip_prefix):
        path = path[len(strip_prefix):] or "/"
        if not path.startswith("/"):
            path = "/" + path
    if add_prefix:
        path = normalize_path(add_prefix.rstrip("/") + "/" + path.lstrip("/"))
    return normalize_path(path)


def cors_headers(origin="*", methods=("GET", "POST", "PUT", "PATCH", "DELETE",
                                      "OPTIONS"),
                 headers=("content-type", "authorization", "x-api-key"),
                 max_age=86400):
    return {
        "access-control-allow-origin": origin,
        "access-control-allow-methods": ", ".join(methods),
        "access-control-allow-headers": ", ".join(headers),
        "access-control-max-age": str(max_age),
    }


def security_headers():
    return {
        "x-content-type-options": "nosniff",
        "x-frame-options": "DENY",
        "referrer-policy": "no-referrer",
        "cache-control": "no-store",
    }


class Transformer:
    def __init__(self, request_add=None, request_remove=None,
                 response_add=None, response_remove=None):
        self.request_add = request_add or {}
        self.request_remove = request_remove or []
        self.response_add = response_add or {}
        self.response_remove = response_remove or []

    def transform_request(self, request, route=None):
        request.headers = apply_header_rules(
            strip_hop_by_hop(request.headers),
            add=self.request_add, remove=self.request_remove)
        request.headers["x-forwarded-for"] = request.client_ip
        request.headers["x-request-id"] = request.request_id
        if route is not None and route.strip_prefix:
            request.headers["x-original-path"] = request.path
            request.path = rewrite_path(request.path,
                                        strip_prefix=route.strip_prefix)
        return request

    def transform_response(self, response, request=None):
        response.headers = apply_header_rules(
            strip_hop_by_hop(response.headers),
            add=self.response_add, remove=self.response_remove)
        for name, value in security_headers().items():
            response.headers.setdefault(name, value)
        if request is not None:
            response.headers["x-request-id"] = request.request_id
        return response
