"""Security middleware, Valkey rate limiting, and SSE concurrency guards."""

from __future__ import annotations

import json
import re
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass
from typing import Any

import redis
import structlog
from fastapi import HTTPException, Request, status
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from optz_spark.config import Settings
from optz_spark.logging_utils import get_logger
from optz_spark.observability.metrics import METRICS
from optz_spark.observability.tracing import (
    traced_span,
    use_extracted_trace_context,
)

logger = get_logger(__name__)

_SAFE_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_UUID_OR_RUN_SEGMENT_RE = re.compile(
    r"/(?:run-[0-9a-f]+|[0-9a-f]{8,}|app-[A-Za-z0-9_-]+)"
)


def _normalize_metrics_path(path: str) -> str:
    """Collapse high-cardinality run/app identifiers for Prometheus labels."""
    return _UUID_OR_RUN_SEGMENT_RE.sub("/:id", path)


def get_client_ip(request: Request) -> str:
    """Extract client IP address for per-IP rate limiting."""
    cf_ip = request.headers.get("cf-connecting-ip")
    if cf_ip and cf_ip.strip():
        return cf_ip.strip()
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        first = forwarded.split(",", 1)[0].strip()
        if first:
            return first
    if request.client is not None and request.client.host:
        return str(request.client.host)
    return "unknown"


@dataclass(frozen=True)
class RateLimitDecision:
    """Outcome of a sliding-window rate-limit check."""

    allowed: bool
    limit: int
    remaining: int
    retry_after_seconds: int


class SlidingWindowRateLimiter:
    """Valkey-backed sliding-window rate limiter with in-memory fallback."""

    def __init__(
        self,
        settings: Settings,
        redis_client: redis.Redis[str] | None = None,
    ) -> None:
        """Initialize the sliding-window rate limiter.

        Args:
            settings: Active application Settings.
            redis_client: Optional injected Valkey/Redis client.
        """
        self._settings = settings
        self._redis = redis_client
        self._redis_checked = redis_client is not None
        self._lock = threading.Lock()
        self._windows: dict[str, deque[float]] = {}

    def _get_redis(self) -> redis.Redis[str] | None:
        if not self._redis_checked:
            self._redis_checked = True
            try:
                client: redis.Redis[str] = redis.from_url(
                    self._settings.redis_url,
                    decode_responses=True,
                    socket_connect_timeout=1.0,
                    socket_timeout=self._settings.redis_socket_timeout_seconds,
                )
                client.ping()
                self._redis = client
            except Exception:
                self._redis = None
        return self._redis

    def close(self) -> None:
        """Close any active Valkey/Redis client."""
        if self._redis is not None:
            try:
                self._redis.close()
            except Exception as exc:
                logger.warning("ratelimit_redis_close_failed", error=str(exc))
            self._redis = None

    def check(
        self,
        *,
        bucket: str,
        limit: int,
        window_seconds: int = 60,
    ) -> RateLimitDecision:
        """Evaluate and record a request against a sliding window.

        Args:
            bucket: Unique rate-limit bucket key (e.g. ``login:127.0.0.1``).
            limit: Maximum permitted requests inside ``window_seconds``.
            window_seconds: Sliding window duration in seconds.

        Returns:
            RateLimitDecision indicating whether the request is permitted.
        """
        if not self._settings.rate_limit_enabled or limit <= 0:
            return RateLimitDecision(True, limit, limit, 0)

        now = time.time()
        window_start = now - float(window_seconds)
        redis_key = f"optz:rl:v1:{bucket}"

        client = self._get_redis()
        if client is not None:
            try:
                member = f"{now:.6f}:{uuid.uuid4().hex[:8]}"
                pipe = client.pipeline(transaction=True)
                pipe.zremrangebyscore(redis_key, 0, window_start)
                pipe.zcard(redis_key)
                _, current_count = pipe.execute()
                count = int(current_count)
                if count >= limit:
                    oldest = client.zrange(redis_key, 0, 0, withscores=True)
                    retry_after = window_seconds
                    if oldest:
                        oldest_ts = float(oldest[0][1])
                        retry_after = max(
                            1, int(window_seconds - (now - oldest_ts)) + 1
                        )
                    return RateLimitDecision(False, limit, 0, retry_after)
                pipe = client.pipeline(transaction=True)
                pipe.zadd(redis_key, {member: now})
                pipe.expire(redis_key, window_seconds + 5)
                pipe.execute()
                return RateLimitDecision(
                    True, limit, max(0, limit - count - 1), 0
                )
            except Exception as exc:
                logger.warning("ratelimit_redis_fallback", error=str(exc))

        with self._lock:
            dq = self._windows.setdefault(bucket, deque())
            while dq and dq[0] <= window_start:
                dq.popleft()
            if len(dq) >= limit:
                retry_after = max(1, int(window_seconds - (now - dq[0])) + 1)
                return RateLimitDecision(False, limit, 0, retry_after)
            dq.append(now)
            return RateLimitDecision(True, limit, max(0, limit - len(dq)), 0)

    def enforce(
        self,
        *,
        scope: str,
        identifier: str,
        limit: int,
        window_seconds: int = 60,
    ) -> RateLimitDecision:
        """Enforce a rate limit or raise HTTP 429 with ``Retry-After``.

        Args:
            scope: Logical endpoint scope name.
            identifier: IP address or tenant identifier.
            limit: Maximum permitted requests in the window.
            window_seconds: Sliding window length in seconds.

        Returns:
            Permitted RateLimitDecision.

        Raises:
            HTTPException: 429 Too Many Requests when limit is exceeded.
        """
        decision = self.check(
            bucket=f"{scope}:{identifier}",
            limit=limit,
            window_seconds=window_seconds,
        )
        if not decision.allowed:
            METRICS.record_rate_limit_rejection(scope)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please retry later.",
                headers={"Retry-After": str(decision.retry_after_seconds)},
            )
        return decision


class SSEConcurrencyLimiter:
    """Caps concurrent active SSE streams per user with Valkey/memory sync."""

    def __init__(
        self,
        settings: Settings,
        redis_client: redis.Redis[str] | None = None,
    ) -> None:
        """Initialize the per-user SSE concurrency limiter."""
        self._settings = settings
        self._redis = redis_client
        self._redis_checked = redis_client is not None
        self._lock = threading.Lock()
        self._counts: dict[str, int] = {}

    def _get_redis(self) -> redis.Redis[str] | None:
        if not self._redis_checked:
            self._redis_checked = True
            try:
                client: redis.Redis[str] = redis.from_url(
                    self._settings.redis_url,
                    decode_responses=True,
                    socket_connect_timeout=1.0,
                    socket_timeout=self._settings.redis_socket_timeout_seconds,
                )
                client.ping()
                self._redis = client
            except Exception:
                self._redis = None
        return self._redis

    def close(self) -> None:
        """Close any active Valkey/Redis client."""
        if self._redis is not None:
            try:
                self._redis.close()
            except Exception as exc:
                logger.warning("sse_limiter_redis_close_failed", error=str(exc))
            self._redis = None

    def acquire(self, user_key: str) -> None:
        """Reserve an active SSE slot for ``user_key`` or raise HTTP 429."""
        cap = max(int(self._settings.max_concurrent_sse_per_user), 1)
        redis_key = f"optz:sse:active:{user_key}"
        client = self._get_redis()
        if client is not None:
            try:
                current = int(client.incr(redis_key))
                client.expire(redis_key, 300)
                if current > cap:
                    client.decr(redis_key)
                    METRICS.record_rate_limit_rejection("sse_concurrency")
                    raise HTTPException(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail=(
                            "Maximum concurrent SSE connections reached "
                            "for this user."
                        ),
                        headers={"Retry-After": "10"},
                    )
                METRICS.inc_sse_streams(1)
                return
            except HTTPException:
                raise
            except Exception as exc:
                logger.warning("sse_limiter_redis_fallback", error=str(exc))

        with self._lock:
            current = self._counts.get(user_key, 0)
            if current >= cap:
                METRICS.record_rate_limit_rejection("sse_concurrency")
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=(
                        "Maximum concurrent SSE connections reached "
                        "for this user."
                    ),
                    headers={"Retry-After": "10"},
                )
            self._counts[user_key] = current + 1
            METRICS.inc_sse_streams(1)

    def release(self, user_key: str) -> None:
        """Release a previously acquired SSE slot for ``user_key``."""
        redis_key = f"optz:sse:active:{user_key}"
        client = self._get_redis()
        if client is not None:
            try:
                remaining = int(client.decr(redis_key))
                if remaining <= 0:
                    client.delete(redis_key)
                METRICS.inc_sse_streams(-1)
                return
            except Exception as exc:
                logger.warning("sse_limiter_release_fallback", error=str(exc))
        with self._lock:
            cur = self._counts.get(user_key, 0)
            if cur <= 1:
                self._counts.pop(user_key, None)
            else:
                self._counts[user_key] = cur - 1
            METRICS.inc_sse_streams(-1)


class SecurityHeadersMiddleware:
    """ASGI middleware injecting OWASP security headers on HTTP responses."""

    def __init__(self, app: ASGIApp) -> None:
        """Wrap an ASGI application."""
        self._app = app

    async def __call__(
        self, scope: Scope, receive: Receive, send: Send
    ) -> None:
        """Append hardened security headers to HTTP response starts."""
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        path = str(scope.get("path", ""))

        is_api_route = (
            path.startswith("/api/")
            or path.startswith("/health/")
            or path in {"/metrics", "/docs", "/redoc", "/openapi.json"}
        )
        csp_value = (
            b"default-src 'none'; frame-ancestors 'none'"
            if is_api_route
            else (
                b"default-src 'self'; "
                b"script-src 'self' 'unsafe-inline'; "
                b"style-src 'self' 'unsafe-inline'; "
                b"img-src 'self' data: blob:; "
                b"font-src 'self' data:; "
                b"connect-src 'self'; "
                b"frame-ancestors 'none'; "
                b"base-uri 'self'"
            )
        )

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                raw_headers: list[tuple[bytes, bytes]] = list(
                    message.get("headers", [])
                )
                existing = {k.lower() for k, _ in raw_headers}
                security_headers: list[tuple[bytes, bytes]] = [
                    (
                        b"strict-transport-security",
                        b"max-age=31536000; includeSubDomains",
                    ),
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"no-referrer"),
                    (
                        b"permissions-policy",
                        b"geolocation=(), microphone=(), camera=()",
                    ),
                    (b"content-security-policy", csp_value),
                ]
                if path.startswith("/api/"):
                    security_headers.append((b"cache-control", b"no-store"))
                for h_key, h_val in security_headers:
                    if h_key not in existing:
                        raw_headers.append((h_key, h_val))
                message = {**message, "headers": raw_headers}
            await send(message)

        await self._app(scope, receive, send_with_headers)


class RequestBodyLimitMiddleware:
    """ASGI middleware enforcing a hard maximum request body byte size."""

    def __init__(self, app: ASGIApp, max_body_bytes: int = 1_048_576) -> None:
        """Initialize body cap middleware.

        Args:
            app: Downstream ASGI app.
            max_body_bytes: Maximum allowed request payload bytes.
        """
        self._app = app
        self._max_body_bytes = max(int(max_body_bytes), 1024)

    async def _send_413(self, send: Send) -> None:
        body = json.dumps(
            {
                "detail": (
                    "Request payload exceeds maximum allowed size of "
                    f"{self._max_body_bytes} bytes."
                )
            }
        ).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})

    async def __call__(
        self, scope: Scope, receive: Receive, send: Send
    ) -> None:
        """Reject payloads exceeding ``max_body_bytes`` with HTTP 413."""
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        headers_dict = {
            k.lower(): v.decode("latin-1") for k, v in scope.get("headers", [])
        }
        content_len = headers_dict.get(b"content-length")
        if content_len is not None:
            try:
                if int(content_len) > self._max_body_bytes:
                    await self._send_413(send)
                    return
            except ValueError:
                pass

        received_bytes = 0
        overflowed = False

        async def bounded_receive() -> Message:
            nonlocal received_bytes, overflowed
            msg = await receive()
            if msg["type"] == "http.request":
                chunk = msg.get("body", b"")
                received_bytes += len(chunk)
                if received_bytes > self._max_body_bytes:
                    overflowed = True
                    raise _PayloadTooLargeError()
            return msg

        try:
            await self._app(scope, bounded_receive, send)
        except _PayloadTooLargeError:
            if overflowed:
                await self._send_413(send)


class _PayloadTooLargeError(Exception):
    """Internal control-flow signal when streamed body exceeds limit."""


class RequestContextAndRateLimitMiddleware:
    """ASGI middleware for X-Request-ID, W3C tracing, metrics & global RL."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        rate_limiter: SlidingWindowRateLimiter,
        settings: Settings,
    ) -> None:
        """Initialize correlation, tracing, metrics, and global IP limiter."""
        self._app = app
        self._rate_limiter = rate_limiter
        self._settings = settings

    async def __call__(
        self, scope: Scope, receive: Receive, send: Send
    ) -> None:
        """Bind request context, apply global per-IP cap, and record metrics."""
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        raw_headers = {
            k.decode("latin-1").lower(): v.decode("latin-1")
            for k, v in scope.get("headers", [])
        }
        incoming_id = raw_headers.get("x-request-id", "").strip()
        request_id = (
            incoming_id
            if _SAFE_REQUEST_ID_RE.match(incoming_id)
            else uuid.uuid4().hex
        )
        method = str(scope.get("method", "GET"))
        path = str(scope.get("path", "/"))
        client = scope.get("client")
        forwarded = raw_headers.get("x-forwarded-for", "")
        client_ip = (
            forwarded.split(",", 1)[0].strip()
            if forwarded
            else (str(client[0]) if client else "unknown")
        )

        scope.setdefault("state", {})["request_id"] = request_id
        structlog.contextvars.bind_contextvars(
            request_id=request_id,
            http_method=method,
            http_path=path,
        )

        # Global per-IP rate limit on /api/* endpoints.
        if path.startswith("/api/"):
            decision = self._rate_limiter.check(
                bucket=f"global:{client_ip}",
                limit=self._settings.rate_limit_global_per_min,
                window_seconds=60,
            )
            if not decision.allowed:
                METRICS.record_rate_limit_rejection("global")
                body = json.dumps(
                    {"detail": "Global API rate limit exceeded."}
                ).encode("utf-8")
                await send(
                    {
                        "type": "http.response.start",
                        "status": 429,
                        "headers": [
                            (b"content-type", b"application/json"),
                            (b"x-request-id", request_id.encode("ascii")),
                            (
                                b"retry-after",
                                str(decision.retry_after_seconds).encode(
                                    "ascii"
                                ),
                            ),
                            (
                                b"content-length",
                                str(len(body)).encode("ascii"),
                            ),
                        ],
                    }
                )
                await send({"type": "http.response.body", "body": body})
                structlog.contextvars.clear_contextvars()
                return

        t0 = time.perf_counter()
        status_code = 500

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                hdrs: list[tuple[bytes, bytes]] = list(
                    message.get("headers", [])
                )
                hdrs.append((b"x-request-id", request_id.encode("ascii")))
                message = {**message, "headers": hdrs}
            await send(message)

        trace_carrier: dict[str, str] = {}
        if "traceparent" in raw_headers:
            trace_carrier["traceparent"] = raw_headers["traceparent"]
        if "tracestate" in raw_headers:
            trace_carrier["tracestate"] = raw_headers["tracestate"]

        try:
            with (
                use_extracted_trace_context(trace_carrier or None),
                traced_span(
                    f"http.{method}.{_normalize_metrics_path(path)}",
                    span_kind="CHAIN",
                    attributes={
                        "http.method": method,
                        "http.route": _normalize_metrics_path(path),
                        "request.id": request_id,
                    },
                ) as span,
            ):
                await self._app(scope, receive, send_with_request_id)
                span.set_attribute("http.status_code", status_code)
        finally:
            elapsed = time.perf_counter() - t0
            METRICS.observe_http_request(
                method=method,
                path=_normalize_metrics_path(path),
                status_code=status_code,
                duration_seconds=elapsed,
            )
            structlog.contextvars.clear_contextvars()


def sanitized_error_payload(
    detail: str, request_id: str | None = None
) -> dict[str, Any]:
    """Build a sanitized JSON error payload without internal traces."""
    payload: dict[str, Any] = {"detail": detail}
    if request_id:
        payload["request_id"] = request_id
    return payload
