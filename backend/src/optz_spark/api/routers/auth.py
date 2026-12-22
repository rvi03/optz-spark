"""Authentication, session, and single-use SSE stream ticket routes."""

from __future__ import annotations

import hmac

from fastapi import APIRouter, HTTPException, Request, status

from optz_spark.api.schemas import (
    LoginRequest,
    LoginResponse,
    LogoutResponse,
    StreamTicketResponse,
)
from optz_spark.api.security_middleware import get_client_ip
from optz_spark.api.state import AuthDep, CurrentUser, RuntimeDep
from optz_spark.auth.jwt_auth import UserPrincipal
from optz_spark.db.repository import get_run_record

router = APIRouter(tags=["auth"])


@router.post("/api/v1/auth/login", response_model=LoginResponse)
def login(
    request: Request,
    payload: LoginRequest,
    authenticator: AuthDep,
    runtime: RuntimeDep,
) -> LoginResponse:
    """Authenticate username/password (no MFA) and return a Bearer JWT."""
    cfg = runtime.settings
    runtime.rate_limiter.enforce(
        scope="login",
        identifier=get_client_ip(request),
        limit=cfg.rate_limit_login_per_min,
        window_seconds=60,
    )
    if cfg.auth_mode.strip().lower() == "cognito_oidc":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Use Amazon Cognito OIDC login flow in cognito_oidc mode.",
        )
    user_ok = hmac.compare_digest(payload.username, cfg.demo_username)
    pass_ok = hmac.compare_digest(payload.password, cfg.demo_password)
    if not (user_ok and pass_ok):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )
    token, expires_in = authenticator.issue_local_token(
        username=payload.username,
        tenant_id=cfg.default_tenant_id,
    )
    return LoginResponse(
        access_token=token,
        expires_in=expires_in,
        username=payload.username,
        tenant_id=cfg.default_tenant_id,
        auth_mode=cfg.auth_mode,
    )


@router.post("/api/v1/auth/logout", response_model=LogoutResponse)
def logout(
    user: CurrentUser,
    authenticator: AuthDep,
) -> LogoutResponse:
    """Revoke the caller's JWT server-side via the JTI blocklist."""
    authenticator.revoke_principal(user)
    return LogoutResponse(revoked=True, message="Session token revoked.")


@router.get("/api/v1/auth/me", response_model=UserPrincipal)
def auth_me(user: CurrentUser) -> UserPrincipal:
    """Return current authenticated user identity and tenant claim."""
    return user


@router.post(
    "/api/v1/runs/{run_id}/stream-ticket",
    response_model=StreamTicketResponse,
)
def create_run_stream_ticket(
    run_id: str,
    user: CurrentUser,
    runtime: RuntimeDep,
) -> StreamTicketResponse:
    """Issue a short-lived single-use SSE stream ticket for a tenant run."""
    rec = get_run_record(run_id, tenant_id=user.tenant_id)
    if rec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Run '{run_id}' not found.",
        )
    ticket, ttl = runtime.ticket_store.issue_ticket(
        run_id=run_id, principal=user
    )
    return StreamTicketResponse(
        ticket=ticket,
        expires_in=ttl,
        events_url=f"/api/v1/runs/{run_id}/events?ticket={ticket}",
    )
