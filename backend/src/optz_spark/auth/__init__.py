"""Authentication exports for Optz-Spark FastAPI backend."""

from optz_spark.auth.jwt_auth import (
    JWTAuthenticator,
    SSEStreamTicketStore,
    TokenRevocationStore,
    UserPrincipal,
    get_authenticator,
    get_current_user,
)

__all__ = [
    "JWTAuthenticator",
    "SSEStreamTicketStore",
    "TokenRevocationStore",
    "UserPrincipal",
    "get_authenticator",
    "get_current_user",
]
