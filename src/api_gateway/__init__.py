# API Gateway Platform — dependency-free gateway subsystems in pure Python.
from .auth import Authenticator, sign_request, verify_signature
from .cache import ResponseCache
from .circuit_breaker import CircuitBreaker, CircuitBreakerRegistry
from .config import GatewayConfig, default_config, load_config
from .errors import (AuthError, CircuitOpenError, ForbiddenError, GatewayError,
                     MethodNotAllowedError, NotFoundError, RateLimitError,
                     UpstreamError, ValidationError)
from .gateway import ApiGateway
from .health import HealthChecker
from .load_balancer import LoadBalancer
from .metrics import MetricsCollector
from .models import ApiKey, Consumer, Request, Response, Route, Target, Upstream
from .rate_limiter import (FixedWindowLimiter, RateLimiter, SlidingWindowLimiter,
                           TokenBucket)
from .registry import ServiceRegistry
from .retry import RetryPolicy
from .router import Router
from .validation import validate_config, validate_payload

__version__ = "1.0.0"

__all__ = [
    "ApiGateway", "GatewayConfig", "default_config", "load_config",
    "Request", "Response", "Route", "Upstream", "Target", "ApiKey", "Consumer",
    "Router", "ServiceRegistry", "LoadBalancer", "Authenticator",
    "sign_request", "verify_signature", "RateLimiter", "TokenBucket",
    "FixedWindowLimiter", "SlidingWindowLimiter", "ResponseCache",
    "CircuitBreaker", "CircuitBreakerRegistry", "RetryPolicy",
    "MetricsCollector", "HealthChecker", "validate_config", "validate_payload",
    "GatewayError", "NotFoundError", "MethodNotAllowedError", "AuthError",
    "ForbiddenError", "RateLimitError", "UpstreamError", "CircuitOpenError",
    "ValidationError", "__version__",
]
