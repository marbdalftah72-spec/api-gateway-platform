# Authentication: API keys, bearer tokens, scopes, HMAC signing.
import hashlib
import hmac
import time

from .errors import AuthError, ForbiddenError
from .models import ApiKey


class Authenticator:
    def __init__(self, api_keys=None, clock=None):
        self._keys = {}
        self.clock = clock or time.time
        for key in api_keys or []:
            self.add_key(key)

    def add_key(self, key):
        if isinstance(key, dict):
            key = ApiKey.from_dict(key)
        self._keys[key.key] = key
        return key

    def revoke(self, key_value):
        key = self._keys.get(key_value)
        if key is None:
            return False
        key.enabled = False
        return True

    def remove(self, key_value):
        return self._keys.pop(key_value, None) is not None

    def list_keys(self):
        return [k.to_dict() for k in self._keys.values()]

    def extract_credential(self, request):
        api_key = request.header("x-api-key")
        if api_key:
            return api_key.strip()
        auth = request.header("authorization", "")
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
        if auth.lower().startswith("apikey "):
            return auth[7:].strip()
        return request.query.get("api_key") if isinstance(request.query, dict) else None

    def authenticate(self, request, required_scopes=None):
        credential = self.extract_credential(request)
        if not credential:
            raise AuthError("missing API key (X-API-Key or Authorization: Bearer)")
        key = self._keys.get(credential)
        if key is None:
            # constant-shape failure; do not reveal whether a key exists
            raise AuthError("invalid API key")
        if not key.enabled:
            raise AuthError("API key is disabled")
        if key.expires_at and self.clock() > key.expires_at:
            raise AuthError("API key has expired")
        if required_scopes and not key.has_scopes(required_scopes):
            raise ForbiddenError(
                "missing required scope(s): %s"
                % ", ".join(sorted(set(required_scopes) - set(key.scopes))))
        request.api_key = key
        request.consumer = key.consumer
        return key

    def authorize(self, key, required_scopes):
        if required_scopes and not key.has_scopes(required_scopes):
            raise ForbiddenError("missing required scope(s)")
        return True


def sign_request(secret, method, path, body=b"", timestamp=None):
    ts = str(int(timestamp if timestamp is not None else time.time()))
    if isinstance(body, str):
        body = body.encode("utf-8")
    payload = "\n".join([method.upper(), path, ts,
                         hashlib.sha256(body or b"").hexdigest()])
    signature = hmac.new(str(secret).encode("utf-8"), payload.encode("utf-8"),
                         hashlib.sha256).hexdigest()
    return {"x-timestamp": ts, "x-signature": signature}


def verify_signature(secret, method, path, body, timestamp, signature,
                     max_skew=300, clock=None):
    now = (clock or time.time)()
    try:
        ts = int(timestamp)
    except (TypeError, ValueError):
        return False
    if abs(now - ts) > max_skew:
        return False
    expected = sign_request(secret, method, path, body, timestamp=ts)["x-signature"]
    return hmac.compare_digest(expected, str(signature or ""))
