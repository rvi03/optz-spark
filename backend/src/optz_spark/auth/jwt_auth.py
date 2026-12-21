"""Cognito/OIDC JWKS, local JWT auth, JTI revocation, and SSE stream tickets."""

from __future__ import annotations

import hashlib
import hmac
import json
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

import jwt
import redis
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import InvalidTokenError, PyJWKClient
from pydantic import BaseModel, ConfigDict, Field

from optz_spark.config import Settings, get_settings
from optz_spark.logging_utils import get_logger

logger = get_logger(__name__)

_bearer_scheme = HTTPBearer(auto_error=False)


class UserPrincipal(BaseModel):
    """Authenticated user identity with strict tenant isolation claims."""

    model_config = ConfigDict(extra="forbid")

    sub: str
    username: str
    tenant_id: str
    auth_mode: str
    jti: str = Field(default="", exclude=True)
    token_exp: int = Field(default=0, exclude=True)


class TokenRevocationStore:
    """Valkey-backed JWT JTI revocation blocklist with in-memory fallback."""

    def __init__(
        self,
        settings: Settings | None = None,
        redis_client: redis.Redis[str] | None = None,
    ) -> None:
        """Initialize the revocation store.

        Args:
            settings: Optional runtime Settings override.
            redis_client: Optional pre-configured Valkey/Redis client.
        """
        self._settings = settings or get_settings()
        self._redis = redis_client
        self._redis_checked = redis_client is not None
        self._lock = threading.Lock()
        self._memory_revoked: dict[str, float] = {}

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
        """Release any open Valkey/Redis connection."""
        if self._redis is not None:
            try:
                self._redis.close()
            except Exception as exc:
                logger.warning("revocation_redis_close_failed", error=str(exc))
            self._redis = None

    def revoke(self, jti: str, ttl_seconds: int) -> None:
        """Revoke a JWT identifier until its natural expiration time.

        Args:
            jti: Unique JWT ``jti`` claim.
            ttl_seconds: Remaining token lifetime in seconds.
        """
        if not jti:
            return
        ttl = max(int(ttl_seconds), 60)
        key = f"optz:jwt:revoked:{jti}"
        client = self._get_redis()
        if client is not None:
            try:
                client.setex(key, ttl, "1")
                return
            except Exception as exc:
                logger.warning("revocation_redis_write_failed", error=str(exc))
        with self._lock:
            self._memory_revoked[jti] = time.time() + ttl

    def is_revoked(self, jti: str) -> bool:
        """Return True if ``jti`` has been revoked.

        Args:
            jti: Unique JWT ``jti`` claim.

        Returns:
            True when the token is present in the revocation blocklist.
        """
        if not jti:
            return False
        key = f"optz:jwt:revoked:{jti}"
        client = self._get_redis()
        if client is not None:
            try:
                return bool(client.exists(key))
            except Exception as exc:
                logger.warning("revocation_redis_read_failed", error=str(exc))
        now = time.time()
        with self._lock:
            exp = self._memory_revoked.get(jti)
            if exp is None:
                return False
            if exp <= now:
                self._memory_revoked.pop(jti, None)
                return False
            return True


class SSEStreamTicketStore:
    """Short-lived, single-use signed SSE stream tickets backed by Valkey."""

    def __init__(
        self,
        settings: Settings | None = None,
        redis_client: redis.Redis[str] | None = None,
    ) -> None:
        """Initialize the single-use SSE stream ticket store.

        Args:
            settings: Optional Settings override.
            redis_client: Optional pre-configured Valkey/Redis client.
        """
        self._settings = settings or get_settings()
        self._redis = redis_client
        self._redis_checked = redis_client is not None
        self._lock = threading.Lock()
        self._memory_tickets: dict[str, tuple[str, float]] = {}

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
        """Release any open Valkey/Redis connection."""
        if self._redis is not None:
            try:
                self._redis.close()
            except Exception as exc:
                logger.warning("ticket_redis_close_failed", error=str(exc))
            self._redis = None

    def _sign(self, ticket_id: str, run_id: str, tenant_id: str) -> str:
        msg = f"{ticket_id}:{run_id}:{tenant_id}".encode()
        secret = self._settings.jwt_local_secret.encode("utf-8")
        return hmac.new(secret, msg, hashlib.sha256).hexdigest()

    def issue_ticket(
        self, *, run_id: str, principal: UserPrincipal
    ) -> tuple[str, int]:
        """Mint a single-use HMAC-signed SSE stream ticket for a run.

        Args:
            run_id: Target Spark run identifier.
            principal: Authenticated owner principal.

        Returns:
            Tuple of ``(signed_ticket, expires_in_seconds)``.
        """
        ttl = max(int(self._settings.sse_ticket_ttl_seconds), 5)
        ticket_id = uuid.uuid4().hex
        sig = self._sign(ticket_id, run_id, principal.tenant_id)
        signed_ticket = f"{ticket_id}.{sig}"
        payload = json.dumps(
            {
                "run_id": run_id,
                "sub": principal.sub,
                "username": principal.username,
                "tenant_id": principal.tenant_id,
                "auth_mode": principal.auth_mode,
            }
        )
        key = f"optz:sse:ticket:{ticket_id}"
        client = self._get_redis()
        if client is not None:
            try:
                client.setex(key, ttl, payload)
                return signed_ticket, ttl
            except Exception as exc:
                logger.warning("ticket_redis_write_failed", error=str(exc))
        with self._lock:
            self._memory_tickets[ticket_id] = (payload, time.time() + ttl)
        return signed_ticket, ttl

    def consume_ticket(
        self, *, ticket: str, expected_run_id: str
    ) -> UserPrincipal:
        """Atomically verify and consume a single-use SSE stream ticket.

        Args:
            ticket: Signed ticket string from query parameter.
            expected_run_id: Run identifier from the request path.

        Returns:
            Authenticated UserPrincipal bound to the ticket.

        Raises:
            HTTPException: 401 Unauthorized when ticket is malformed, expired,
                already consumed, or bound to a different run.
        """
        if "." not in ticket:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired stream ticket.",
            )
        ticket_id, provided_sig = ticket.split(".", 1)
        if not ticket_id or not provided_sig:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired stream ticket.",
            )

        raw_payload: str | None = None
        key = f"optz:sse:ticket:{ticket_id}"
        client = self._get_redis()
        if client is not None:
            try:
                raw_payload = client.getdel(key)
            except Exception as exc:
                logger.warning("ticket_redis_consume_failed", error=str(exc))
        if raw_payload is None:
            now = time.time()
            with self._lock:
                entry = self._memory_tickets.pop(ticket_id, None)
                if entry is not None and entry[1] > now:
                    raw_payload = entry[0]

        if raw_payload is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired stream ticket.",
            )

        try:
            data = json.loads(raw_payload)
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid stream ticket payload.",
            ) from exc

        bound_run_id = str(data.get("run_id") or "")
        tenant_id = str(data.get("tenant_id") or "")
        expected_sig = self._sign(ticket_id, bound_run_id, tenant_id)
        if bound_run_id != expected_run_id or not hmac.compare_digest(
            provided_sig, expected_sig
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Stream ticket does not match requested run.",
            )

        return UserPrincipal(
            sub=str(data.get("sub") or ""),
            username=str(data.get("username") or ""),
            tenant_id=tenant_id,
            auth_mode=str(data.get("auth_mode") or "local_dev"),
        )


class JWTAuthenticator:
    """Verifies Cognito/OIDC RS256 tokens via JWKS or local HS256 dev tokens."""

    def __init__(
        self,
        settings: Settings | None = None,
        revocation_store: TokenRevocationStore | None = None,
    ) -> None:
        """Initialize authenticator from runtime settings.

        Args:
            settings: Optional Settings override.
            revocation_store: Optional JTI revocation blocklist store.
        """
        self._settings = settings or get_settings()
        self._revocation_store = revocation_store or TokenRevocationStore(
            self._settings
        )
        self._jwks_client: PyJWKClient | None = (
            PyJWKClient(self._settings.oidc_jwks_url)
            if self._settings.oidc_jwks_url
            else None
        )

    @property
    def revocation_store(self) -> TokenRevocationStore:
        """Return the underlying JTI revocation store."""
        return self._revocation_store

    def issue_local_token(
        self,
        username: str,
        tenant_id: str | None = None,
    ) -> tuple[str, int]:
        """Issue a signed HS256 JWT with a unique JTI for local development.

        Args:
            username: Verified local username.
            tenant_id: Tenant isolation identifier.

        Returns:
            Tuple of ``(jwt_token, expires_in_seconds)``.
        """
        now = datetime.now(UTC)
        expires_in = self._settings.jwt_exp_minutes * 60
        payload: dict[str, Any] = {
            "jti": uuid.uuid4().hex,
            "sub": f"local:{username}",
            "username": username,
            "cognito:username": username,
            "custom:tenant_id": tenant_id or self._settings.default_tenant_id,
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(seconds=expires_in)).timestamp()),
            "iss": self._settings.oidc_issuer_url or "optz-spark-local",
        }
        token = jwt.encode(
            payload,
            self._settings.jwt_local_secret,
            algorithm="HS256",
        )
        return str(token), expires_in

    def revoke_principal(self, principal: UserPrincipal) -> None:
        """Revoke the JWT associated with ``principal`` until its expiry.

        Args:
            principal: Authenticated user principal carrying ``jti`` and
                ``token_exp``.
        """
        if not principal.jti:
            return
        remaining = max(
            principal.token_exp - int(time.time()),
            self._settings.jwt_exp_minutes * 60
            if principal.token_exp <= 0
            else 60,
        )
        self._revocation_store.revoke(principal.jti, remaining)

    def verify_token(self, token: str) -> UserPrincipal:
        """Verify an incoming Bearer JWT and return a UserPrincipal.

        Args:
            token: Raw JWT string (without ``Bearer `` prefix).

        Returns:
            Validated UserPrincipal with tenant_id claim.

        Raises:
            HTTPException: 401 Unauthorized on invalid, expired, revoked, or
                untrusted token.
        """
        mode = self._settings.auth_mode.strip().lower()
        try:
            if mode == "cognito_oidc":
                if self._jwks_client is None:
                    raise HTTPException(
                        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                        detail="OIDC JWKS URL is not configured.",
                    )
                signing_key = self._jwks_client.get_signing_key_from_jwt(token)
                claims = jwt.decode(
                    token,
                    signing_key.key,
                    algorithms=["RS256"],
                    audience=self._settings.oidc_audience or None,
                    issuer=self._settings.oidc_issuer_url or None,
                    options={"verify_aud": bool(self._settings.oidc_audience)},
                )
            else:
                claims = jwt.decode(
                    token,
                    self._settings.jwt_local_secret,
                    algorithms=["HS256"],
                    options={"verify_aud": False},
                )
        except InvalidTokenError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired authentication token.",
            ) from exc

        jti = str(claims.get("jti") or "")
        if jti and self._revocation_store.is_revoked(jti):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication token has been revoked.",
            )

        sub = str(claims.get("sub") or "")
        username = str(
            claims.get("cognito:username")
            or claims.get("username")
            or claims.get("email")
            or sub
        )
        tenant_id = str(
            claims.get("custom:tenant_id")
            or claims.get("tenant_id")
            or self._settings.default_tenant_id
        )
        if not sub:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token missing required subject claim.",
            )
        exp_val = int(claims.get("exp") or 0)
        return UserPrincipal(
            sub=sub,
            username=username,
            tenant_id=tenant_id,
            auth_mode=mode,
            jti=jti,
            token_exp=exp_val,
        )


def get_authenticator(request: Request) -> JWTAuthenticator:
    """FastAPI dependency returning the app-scoped JWTAuthenticator."""
    state_auth = getattr(request.app.state, "authenticator", None)
    if isinstance(state_auth, JWTAuthenticator):
        return state_auth
    return JWTAuthenticator(get_settings())


def get_current_user(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)
    ] = None,
    authenticator: Annotated[
        JWTAuthenticator, Depends(get_authenticator)
    ] = None,  # type: ignore[assignment]
) -> UserPrincipal:
    """Authenticate REST requests strictly via Authorization Bearer header.

    Query-string JWTs are rejected to prevent credential leakage into proxy
    logs, browser history, and referrer headers.

    Args:
        credentials: Parsed Bearer credentials header.
        authenticator: Active JWTAuthenticator instance.

    Returns:
        Authenticated UserPrincipal.

    Raises:
        HTTPException: 401 Unauthorized when no valid Bearer token is supplied.
    """
    raw_token = (
        credentials.credentials
        if credentials is not None and credentials.credentials
        else None
    )
    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Bearer authentication token.",
        )
    return authenticator.verify_token(raw_token)
