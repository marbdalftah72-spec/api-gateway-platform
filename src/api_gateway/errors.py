# Error hierarchy for the gateway. Every error carries an HTTP status so the
# core pipeline can translate failures into responses without string matching.


class GatewayError(Exception):
    status = 500
    code = "gateway_error"

    def __init__(self, message, status=None, code=None):
        super().__init__(message)
        self.message = message
        if status is not None:
            self.status = status
        if code is not None:
            self.code = code

    def to_dict(self):
        return {"error": {"code": self.code, "message": self.message,
                          "status": self.status}}


class NotFoundError(GatewayError):
    status = 404
    code = "not_found"


class MethodNotAllowedError(GatewayError):
    status = 405
    code = "method_not_allowed"


class AuthError(GatewayError):
    status = 401
    code = "unauthorized"


class ForbiddenError(GatewayError):
    status = 403
    code = "forbidden"


class RateLimitError(GatewayError):
    status = 429
    code = "rate_limited"

    def __init__(self, message="rate limit exceeded", retry_after=1.0):
        super().__init__(message)
        self.retry_after = retry_after


class ValidationError(GatewayError):
    status = 400
    code = "validation_error"

    def __init__(self, message, errors=None):
        super().__init__(message)
        self.errors = list(errors or [message])


class UpstreamError(GatewayError):
    status = 502
    code = "bad_gateway"


class CircuitOpenError(GatewayError):
    status = 503
    code = "circuit_open"


class TimeoutGatewayError(GatewayError):
    status = 504
    code = "gateway_timeout"


class ConfigError(GatewayError):
    status = 500
    code = "config_error"
