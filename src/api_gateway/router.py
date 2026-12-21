# Path router: exact, {param} and trailing /* wildcard patterns.
from .errors import MethodNotAllowedError, NotFoundError
from .utils import normalize_path, split_path


def match_pattern(pattern, path):
    # Returns params dict on match, else None.
    pat = split_path(pattern.replace("/*", "/__wildcard__")) \
        if pattern.endswith("/*") else split_path(pattern)
    segs = split_path(path)
    params = {}
    for i, piece in enumerate(pat):
        if piece == "__wildcard__":
            params["*"] = "/".join(segs[i:])
            return params
        if i >= len(segs):
            return None
        if piece.startswith("{") and piece.endswith("}"):
            params[piece[1:-1]] = segs[i]
        elif piece != segs[i]:
            return None
    if len(segs) != len(pat):
        return None
    return params


class Router:
    def __init__(self, routes=None):
        self.routes = []
        for route in routes or []:
            self.add(route)

    def add(self, route):
        self.routes = [r for r in self.routes if r.id != route.id]
        self.routes.append(route)
        self.routes.sort(key=lambda r: r.specificity(), reverse=True)
        return route

    def remove(self, route_id):
        before = len(self.routes)
        self.routes = [r for r in self.routes if r.id != route_id]
        return len(self.routes) != before

    def get(self, route_id):
        for route in self.routes:
            if route.id == route_id:
                return route
        return None

    def list(self, tag=None, upstream=None):
        result = list(self.routes)
        if tag:
            result = [r for r in result if tag in r.tags]
        if upstream:
            result = [r for r in result if r.upstream == upstream]
        return result

    def match(self, method, path):
        method = method.upper()
        path = normalize_path(path)
        path_matched = False
        allowed = []
        for route in self.routes:
            if not route.enabled:
                continue
            params = match_pattern(route.path, path)
            if params is None:
                continue
            path_matched = True
            allowed.extend(route.methods)
            if method in route.methods or method == "HEAD" and "GET" in route.methods:
                return route, params
        if path_matched:
            raise MethodNotAllowedError(
                "method %s not allowed for %s (allowed: %s)"
                % (method, path, ", ".join(sorted(set(allowed)))))
        raise NotFoundError("no route matches %s %s" % (method, path))

    def try_match(self, method, path):
        try:
            return self.match(method, path)
        except Exception:
            return None, {}

    def __len__(self):
        return len(self.routes)
