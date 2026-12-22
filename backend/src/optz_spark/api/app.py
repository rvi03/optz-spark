"""Thin FastAPI application factory wiring lifespan, middleware, and routers."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from optz_spark.agents.ask_ai import SparkAskAIAssistant
from optz_spark.api.routers import (
    ask_ai_router,
    auth_router,
    build_static_spa_router,
    knowledge_router,
    runs_router,
    system_router,
    telemetry_router,
)
from optz_spark.api.security_middleware import (
    RequestBodyLimitMiddleware,
    RequestContextAndRateLimitMiddleware,
    SecurityHeadersMiddleware,
    SlidingWindowRateLimiter,
    SSEConcurrencyLimiter,
    sanitized_error_payload,
)
from optz_spark.api.state import (
    TELEMETRY_SUMMARY_CACHE,
    ApiRuntime,
    BoundedLRUCache,
)
from optz_spark.auth.jwt_auth import (
    JWTAuthenticator,
    SSEStreamTicketStore,
    TokenRevocationStore,
)
from optz_spark.config import Settings, get_settings
from optz_spark.db.session import close_database, configure_database
from optz_spark.llm.gateway import LiveLLMUnavailableError
from optz_spark.logging_utils import configure_logging, get_logger
from optz_spark.observability.tracing import configure_tracing, flush_tracing
from optz_spark.spark_runner import _load_job_catalog
from optz_spark.worker.tasks import ReportProvider

logger = get_logger(__name__)

_PUBLIC_RESOURCE_KEYS: frozenset[str] = frozenset(
    {
        "spark.master",
        "spark.driver.memory",
        "spark.executor.memory",
        "spark.executor.instances",
        "spark.executor.cores",
    }
)

__all__ = [
    "TELEMETRY_SUMMARY_CACHE",
    "BoundedLRUCache",
    "create_app",
    "get_asgi_app",
]


def _register_exception_handlers(app: FastAPI) -> None:
    """Attach sanitized JSON exception handlers to the FastAPI app."""

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        req_id = getattr(request.state, "request_id", None)
        detail = (
            "Internal server error."
            if exc.status_code >= 500
            else str(exc.detail)
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=sanitized_error_payload(detail, req_id),
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        req_id = getattr(request.state, "request_id", None)
        fields = [
            ".".join(str(part) for part in err.get("loc", ()))
            for err in exc.errors()[:5]
        ]
        detail = (
            "Request validation failed for fields: " + ", ".join(fields)
            if fields
            else "Invalid request payload."
        )
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=sanitized_error_payload(detail, req_id),
        )

    @app.exception_handler(LiveLLMUnavailableError)
    async def live_llm_unavailable_handler(
        request: Request, exc: LiveLLMUnavailableError
    ) -> JSONResponse:
        req_id = getattr(request.state, "request_id", None)
        logger.error("live_llm_unavailable", request_id=req_id, error=str(exc))
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=sanitized_error_payload(
                "Live LLM service is currently unavailable.", req_id
            ),
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        req_id = getattr(request.state, "request_id", None)
        logger.exception(
            "unhandled_api_exception",
            request_id=req_id,
            error_type=type(exc).__name__,
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=sanitized_error_payload("Internal server error.", req_id),
        )


def _register_middleware(
    app: FastAPI, cfg: Settings, rate_limiter: SlidingWindowRateLimiter
) -> None:
    """Attach security, rate-limit, CORS, and body-limit middleware."""
    origins = cfg.parsed_cors_origins or ["http://127.0.0.1:3000"]
    app.add_middleware(
        RequestBodyLimitMiddleware,
        max_body_bytes=cfg.max_request_body_bytes,
    )
    app.add_middleware(
        RequestContextAndRateLimitMiddleware,
        rate_limiter=rate_limiter,
        settings=cfg,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Request-ID",
            "traceparent",
        ],
    )
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=cfg.parsed_allowed_hosts,
    )
    app.add_middleware(SecurityHeadersMiddleware)


def create_app(
    *,
    settings: Settings | None = None,
    database_url: str | None = None,
    use_live_stores: bool = True,
    use_celery_dispatch: bool = True,
    report_provider: ReportProvider | None = None,
    dispatcher: Callable[..., None] | None = None,
) -> FastAPI:
    """Build and configure the Optz-Spark FastAPI application.

    Args:
        settings: Optional Settings override.
        database_url: Optional SQLAlchemy DB URL (e.g. SQLite for unit tests).
        use_live_stores: Connect to live Neo4j/Qdrant/Graphiti/Postgres.
        use_celery_dispatch: Dispatch runs via Celery broker when True, else
            execute via local background thread/synchronous runner.
        report_provider: Optional deterministic TelemetryReport provider for
            zero-Docker unit tests.
        dispatcher: Optional custom async run dispatcher hook.

    Returns:
        Configured FastAPI instance.
    """
    configure_logging()
    cfg = settings or get_settings()
    cfg.validate_production_security()
    configure_tracing(cfg)
    configure_database(
        database_url=database_url,
        settings=cfg,
        create_tables=True,
    )

    common_configs, job_catalog = _load_job_catalog(cfg.repo_root)
    public_resource_configs = {
        key: value
        for key, value in common_configs.items()
        if key in _PUBLIC_RESOURCE_KEYS
    }
    revocation_store = TokenRevocationStore(cfg)
    ticket_store = SSEStreamTicketStore(cfg)
    authenticator_inst = JWTAuthenticator(
        settings=cfg, revocation_store=revocation_store
    )
    rate_limiter = SlidingWindowRateLimiter(cfg)
    sse_limiter = SSEConcurrencyLimiter(cfg)
    runtime = ApiRuntime(
        settings=cfg,
        use_live_stores=use_live_stores,
        use_celery_dispatch=use_celery_dispatch,
        job_catalog=job_catalog,
        public_resource_configs=public_resource_configs,
        ask_assistant=SparkAskAIAssistant(settings=cfg),
        revocation_store=revocation_store,
        ticket_store=ticket_store,
        authenticator=authenticator_inst,
        rate_limiter=rate_limiter,
        sse_limiter=sse_limiter,
        report_provider=report_provider,
        dispatcher=dispatcher,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        configure_database(
            database_url=database_url,
            settings=cfg,
            create_tables=True,
        )
        runtime.ensure_default_startup_run()
        try:
            yield
        finally:
            runtime.close()
            close_database()
            flush_tracing()

    is_local = cfg.app_env == "local"
    app = FastAPI(
        title="Optz-Spark API",
        version="0.1.0",
        description=(
            "Agentic Apache Spark 3.5 Optimization Platform API. Internal "
            "architecture and evaluation endpoints are strictly read-only."
        ),
        docs_url="/docs" if is_local else None,
        redoc_url="/redoc" if is_local else None,
        openapi_url="/openapi.json" if is_local else None,
        lifespan=lifespan,
    )
    app.state.runtime = runtime
    app.state.settings = cfg
    app.state.authenticator = authenticator_inst
    app.state.revocation_store = revocation_store
    app.state.ticket_store = ticket_store
    app.state.rate_limiter = rate_limiter
    app.state.sse_limiter = sse_limiter

    _register_exception_handlers(app)
    _register_middleware(app, cfg, rate_limiter)

    app.include_router(system_router)
    app.include_router(auth_router)
    app.include_router(runs_router)
    app.include_router(ask_ai_router)
    app.include_router(telemetry_router)
    app.include_router(knowledge_router)

    static_router = build_static_spa_router(cfg.repo_root / "frontend" / "out")
    if static_router is not None:
        app.include_router(static_router)

    return app


def get_asgi_app() -> FastAPI:
    """Factory entry point for Uvicorn (``optz_spark.api.app:get_asgi_app``)."""
    return create_app()
