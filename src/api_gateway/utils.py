# Small shared helpers: paths, JSON, ids, header normalisation, timing.
import hashlib
import itertools
import json
import re
import time
import uuid
from urllib.parse import parse_qsl, urlparse

_counter = itertools.count(1)


def now():
    return time.time()


def generate_id(prefix="req"):
    return "%s-%06d-%s" % (prefix, next(_counter), uuid.uuid4().hex[:8])


def normalize_path(path):
    if not path:
        return "/"
    parsed = urlparse(path)
    p = parsed.path or "/"
    if not p.startswith("/"):
        p = "/" + p
    p = re.sub(r"/+", "/", p)
    if len(p) > 1 and p.endswith("/"):
        p = p.rstrip("/")
    return p or "/"


def split_path(path):
    return [seg for seg in normalize_path(path).split("/") if seg != ""]


def parse_query(path_or_qs):
    if "?" in path_or_qs:
        qs = path_or_qs.split("?", 1)[1]
    elif "=" in path_or_qs:
        qs = path_or_qs
    else:
        qs = ""
    result = {}
    for key, value in parse_qsl(qs, keep_blank_values=True):
        if key in result:
            prev = result[key]
            result[key] = prev + [value] if isinstance(prev, list) else [prev, value]
        else:
            result[key] = value
    return result


def normalize_headers(headers):
    return {str(k).lower(): str(v) for k, v in dict(headers or {}).items()}


def json_dumps(obj, indent=None):
    return json.dumps(obj, indent=indent, sort_keys=True, ensure_ascii=False,
                      default=str)


def json_loads(text, default=None):
    if text is None or text == "" or text == b"":
        return default
    if isinstance(text, bytes):
        text = text.decode("utf-8", "replace")
    try:
        return json.loads(text)
    except (ValueError, TypeError):
        return default


def content_hash(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data or b"").hexdigest()


def clamp(value, low, high):
    return max(low, min(high, value))


def percentile(values, pct):
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    rank = (pct / 100.0) * (len(ordered) - 1)
    low = int(rank)
    high = min(low + 1, len(ordered) - 1)
    frac = rank - low
    return ordered[low] * (1 - frac) + ordered[high] * frac


def format_bytes(n):
    units = ["B", "KiB", "MiB", "GiB", "TiB"]
    size = float(n)
    for unit in units:
        if size < 1024 or unit == units[-1]:
            return "%.1f %s" % (size, unit)
        size /= 1024.0
    return "%s B" % n


def slugify(text):
    slug = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")
    return slug or "item"
