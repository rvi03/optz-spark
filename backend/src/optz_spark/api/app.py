"""FastAPI application for Optz-Spark with Celery dispatch, SSE, and auth."""

from __future__ import annotations

import hmac
import json
import threading
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sse_starlette.sse import EventSourceResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from optz_spark.agents.ask_ai import (
    AskAIRequest,
    AskAIResponse,
    SparkAskAIAssistant,
)
from optz_spark.api.comparison import build_run_comparison
from optz_spark.api.schemas import (
    AskAIClearHistoryRequest,
    AskAIClearHistoryResponse,
    AskAIHistoryItem,
    AskAIHistoryResponse,
    BeforeAfterComparison,
    JobCatalogItem,
    LoginRequest,
    LoginResponse,
    LogoutResponse,
    RunComparisonResponse,
    RunDetailResponse,
    RunsDashboardResponse,
    RunSummaryItem,
    StreamTicketResponse,
    TriggerRunRequest,
    TriggerRunResponse,
)
from optz_spark.api.security_middleware import (
    RequestBodyLimitMiddleware,
    RequestContextAndRateLimitMiddleware,
    SecurityHeadersMiddleware,
    SlidingWindowRateLimiter,
    SSEConcurrencyLimiter,
    get_client_ip,
    sanitized_error_payload,
)
from optz_spark.auth.jwt_auth import (
    JWTAuthenticator,
    SSEStreamTicketStore,
    TokenRevocationStore,
    UserPrincipal,
    get_authenticator,
    get_current_user,
)
from optz_spark.config import Settings, get_settings
from optz_spark.contracts import EvalScorecard, TelemetryReport
from optz_spark.db.models import SparkRunRecord
from optz_spark.db.repository import (
    clear_ask_ai_messages,
    create_run_record,
    get_latest_eval_scorecard,
    get_run_record,
    list_ask_ai_messages,
    list_run_records,
    save_ask_ai_message,
    save_eval_scorecard,
)
from optz_spark.db.session import close_database, configure_database
from optz_spark.health import check_all_services
from optz_spark.llm.gateway import LiveLLMUnavailableError
from optz_spark.logging_utils import configure_logging, get_logger
from optz_spark.mcp import (
    RULE_SOURCE_TABLES,
    build_duckdb_table_catalog_fallback,
    get_telemetry_component_blueprint,
    memory_list_playbooks,
    memory_search_job_history,
    ontology_get_graph_snapshot,
    spark_docs_hybrid_search,
    telemetry_get_executor_metrics,
    telemetry_get_sql_plans,
    telemetry_get_stage_skew,
    telemetry_get_stage_timeline,
    telemetry_get_stages_page,
    telemetry_get_table_catalog,
)
from optz_spark.observability.metrics import METRICS
from optz_spark.observability.tracing import (
    configure_tracing,
    flush_tracing,
    inject_trace_headers,
)
from optz_spark.spark_runner import _load_job_catalog
from optz_spark.worker.events import stream_run_events
from optz_spark.worker.tasks import (
    ReportProvider,
    execute_spark_run_pipeline,
    run_and_diagnose_task,
)

logger = get_logger(__name__)

_optional_bearer = HTTPBearer(auto_error=False)
CurrentUser = Annotated[UserPrincipal, Depends(get_current_user)]
AuthDep = Annotated[JWTAuthenticator, Depends(get_authenticator)]
_CORE_READINESS_SERVICES: frozenset[str] = frozenset(
    {"postgres", "valkey", "seaweedfs_s3", "neo4j", "qdrant", "litellm"}
)

_SWARM_TOPOLOGY: list[dict[str, Any]] = [
    {
        "id": "deterministic_gate",
        "label": "Deterministic Gate",
        "model_tier": "deterministic ($0)",
        "next": ["telemetry_investigator"],
    },
    {
        "id": "telemetry_investigator",
        "label": "Telemetry Investigator",
        "model_tier": "fast (gpt-4.1-nano)",
        "mcp_server": "telemetry-mcp + memory-mcp",
        "next": ["docs_ontology_researcher"],
    },
    {
        "id": "docs_ontology_researcher",
        "label": "Docs & Ontology Researcher",
        "model_tier": "fast (gpt-4.1-nano)",
        "mcp_server": "spark-docs-mcp + ontology-mcp",
        "next": ["patch_architect"],
    },
    {
        "id": "patch_architect",
        "label": "Patch Architect",
        "model_tier": "reasoning (gpt-4.1-mini)",
        "next": ["critic_verifier"],
    },
    {
        "id": "critic_verifier",
        "label": "Critic Verifier (PySHACL + LLM)",
        "model_tier": "reasoning (gpt-4.1-mini) + PySHACL",
        "mcp_server": "ontology-mcp",
        "next": ["patch_architect (on violation)", "END (verified)"],
    },
]


_CLOUD_VCPU_HOUR_USD: float = 0.085
_TELEMETRY_SUMMARY_CACHE_LOCK = threading.Lock()
_TELEMETRY_SUMMARY_CACHE: dict[
    tuple[str, str, str | None],
    tuple[int, float | None, float | None, int, int, str | None, list[str]],
] = {}


def _parse_json_dict(raw: str | None) -> dict[str, Any]:
    """Decode a JSON object string into a dictionary, or empty on error."""
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (json.JSONDecodeError, TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _extract_run_telemetry_fields(
    rec: SparkRunRecord,
) -> tuple[
    int,
    float | None,
    float | None,
    int,
    int,
    str | None,
    list[str],
]:
    """Extract compact telemetry and bottleneck metadata from a run record."""
    cache_key = (
        rec.run_id,
        rec.status,
        rec.completed_at.isoformat() if rec.completed_at else None,
    )
    if rec.status in {"READY", "FAILED"}:
        with _TELEMETRY_SUMMARY_CACHE_LOCK:
            cached = _TELEMETRY_SUMMARY_CACHE.get(cache_key)
            if cached is not None:
                return cached

    telemetry = _parse_json_dict(rec.telemetry_report_json)
    diagnosis = _parse_json_dict(rec.diagnosis_report_json)

    efficiency = telemetry.get("efficiency")
    eff_dict = efficiency if isinstance(efficiency, dict) else {}
    application = telemetry.get("application")
    app_dict = application if isinstance(application, dict) else {}

    shuffle_write = int(eff_dict.get("total_shuffle_write_bytes") or 0)
    raw_cpu = eff_dict.get("cpu_efficiency_pct")
    cpu_eff = (
        round(float(raw_cpu), 1) if isinstance(raw_cpu, (int, float)) else None
    )
    raw_gc = eff_dict.get("gc_overhead_pct")
    gc_pct = (
        round(float(raw_gc), 1) if isinstance(raw_gc, (int, float)) else None
    )
    executor_cores = int(app_dict.get("total_executor_cores") or 0)

    bottleneck_ids: list[str] = []
    findings = telemetry.get("findings")
    if isinstance(findings, list):
        for item in findings:
            if isinstance(item, dict):
                bn = item.get("bottleneck_id")
                if isinstance(bn, str) and bn:
                    bottleneck_ids.append(bn)

    if not bottleneck_ids:
        root_causes = diagnosis.get("root_causes")
        if isinstance(root_causes, list):
            for rc in root_causes:
                if isinstance(rc, dict):
                    bn = rc.get("bottleneck_id")
                    if isinstance(bn, str) and bn:
                        bottleneck_ids.append(bn)

    finding_count = len(bottleneck_ids)
    top_bottleneck = bottleneck_ids[0] if bottleneck_ids else None
    result = (
        shuffle_write,
        cpu_eff,
        gc_pct,
        executor_cores,
        finding_count,
        top_bottleneck,
        bottleneck_ids,
    )
    if rec.status in {"READY", "FAILED"}:
        with _TELEMETRY_SUMMARY_CACHE_LOCK:
            if len(_TELEMETRY_SUMMARY_CACHE) >= 512:
                _TELEMETRY_SUMMARY_CACHE.clear()
            _TELEMETRY_SUMMARY_CACHE[cache_key] = result
    return result


def _to_run_summary(
    rec: SparkRunRecord,
    comparison: BeforeAfterComparison | None = None,
) -> RunSummaryItem:
    (
        shuffle_write,
        cpu_eff,
        gc_pct,
        executor_cores,
        finding_count,
        top_bottleneck,
        _,
    ) = _extract_run_telemetry_fields(rec)
    return RunSummaryItem(
        run_id=rec.run_id,
        job_id=rec.job_id,
        variant=rec.variant,
        parent_run_id=rec.parent_run_id,
        status=rec.status,
        stage_message=rec.stage_message,
        app_id=rec.app_id,
        duration_ms=rec.duration_ms,
        disk_spill_bytes=rec.disk_spill_bytes,
        shuffle_write_bytes=shuffle_write,
        cpu_efficiency_pct=cpu_eff,
        gc_overhead_pct=gc_pct,
        executor_cores=executor_cores,
        finding_count=finding_count,
        top_bottleneck=top_bottleneck,
        speedup_ratio=comparison.speedup_ratio if comparison else None,
        time_saved_ms=comparison.time_saved_ms if comparison else 0.0,
        verified=rec.verified,
        cost_usd=rec.cost_usd,
        total_tokens=rec.total_tokens,
        created_at=rec.created_at,
        completed_at=rec.completed_at,
    )


def _compute_comparison(
    baseline: SparkRunRecord, patched: SparkRunRecord
) -> BeforeAfterComparison | None:
    if baseline.duration_ms <= 0.0 or patched.duration_ms <= 0.0:
        return None
    speedup = round(baseline.duration_ms / patched.duration_ms, 2)
    saved_ms = round(baseline.duration_ms - patched.duration_ms, 2)
    saved_pct = round((saved_ms / baseline.duration_ms) * 100.0, 1)
    base_spill = baseline.disk_spill_bytes
    patch_spill = patched.disk_spill_bytes
    if base_spill > 0:
        spill_red = round(((base_spill - patch_spill) / base_spill) * 100.0, 1)
    else:
        spill_red = 0.0
    return BeforeAfterComparison(
        baseline_run_id=baseline.run_id,
        patched_run_id=patched.run_id,
        baseline_duration_ms=baseline.duration_ms,
        patched_duration_ms=patched.duration_ms,
        speedup_ratio=speedup,
        time_saved_ms=saved_ms,
        time_saved_pct=saved_pct,
        baseline_disk_spill_bytes=base_spill,
        patched_disk_spill_bytes=patch_spill,
        spill_reduction_pct=spill_red,
    )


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
        if key
        in {
            "spark.master",
            "spark.driver.memory",
            "spark.executor.memory",
            "spark.executor.instances",
            "spark.executor.cores",
        }
    }
    ask_assistant = SparkAskAIAssistant(settings=cfg)
    revocation_store = TokenRevocationStore(cfg)
    ticket_store = SSEStreamTicketStore(cfg)
    authenticator_inst = JWTAuthenticator(
        settings=cfg, revocation_store=revocation_store
    )
    rate_limiter = SlidingWindowRateLimiter(cfg)
    sse_limiter = SSEConcurrencyLimiter(cfg)

    def _ensure_default_startup_run() -> None:
        """Guarantee every curated Spark job has a READY baseline on boot."""
        if not use_live_stores or not job_catalog:
            return
        existing = list_run_records(tenant_id=cfg.default_tenant_id, limit=200)
        active_or_ready = {
            "READY",
            "QUEUED",
            "SPARK_RUNNING",
            "LOGS_PARSED",
            "AGENTS_DIAGNOSING",
        }
        covered_jobs = {
            r.job_id
            for r in existing
            if r.variant == "baseline" and r.status in active_or_ready
        }
        missing_jobs = [
            job_id for job_id in job_catalog if job_id not in covered_jobs
        ]
        if not missing_jobs:
            return

        def _seed_baselines_in_background() -> None:
            import time

            for job_id in missing_jobs:
                try:
                    current = list_run_records(
                        tenant_id=cfg.default_tenant_id,
                        job_id=job_id,
                        limit=10,
                    )
                    if any(
                        r.variant == "baseline" and r.status in active_or_ready
                        for r in current
                    ):
                        continue
                    base_id = f"run-{uuid.uuid4().hex[:10]}"
                    create_run_record(
                        run_id=base_id,
                        tenant_id=cfg.default_tenant_id,
                        job_id=job_id,
                        variant="baseline",
                    )
                    _dispatch_run(
                        base_id,
                        cfg.default_tenant_id,
                        job_id,
                        "baseline",
                        None,
                    )
                    deadline = time.monotonic() + 300.0
                    while time.monotonic() < deadline:
                        rec = get_run_record(
                            base_id, tenant_id=cfg.default_tenant_id
                        )
                        if rec is None or rec.status in ("READY", "FAILED"):
                            break
                        time.sleep(2.5)
                except Exception as exc:
                    logger.warning(
                        "startup_baseline_seed_failed",
                        job_id=job_id,
                        error=str(exc),
                    )

        threading.Thread(
            target=_seed_baselines_in_background,
            name="optz-startup-baseline-seed",
            daemon=True,
        ).start()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        configure_database(
            database_url=database_url,
            settings=cfg,
            create_tables=True,
        )
        _ensure_default_startup_run()
        try:
            yield
        finally:
            revocation_store.close()
            ticket_store.close()
            rate_limiter.close()
            sse_limiter.close()
            ask_assistant.close()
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
    app.state.settings = cfg
    app.state.authenticator = authenticator_inst
    app.state.revocation_store = revocation_store
    app.state.ticket_store = ticket_store
    app.state.rate_limiter = rate_limiter
    app.state.sse_limiter = sse_limiter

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

    def _dispatch_run(
        run_id: str,
        tenant_id: str,
        job_id: str,
        variant: str,
        parent_run_id: str | None,
    ) -> None:
        trace_headers = inject_trace_headers()
        if dispatcher is not None:
            dispatcher(run_id, tenant_id, job_id, variant, parent_run_id)
            return

        if report_provider is not None or not use_celery_dispatch:
            if cfg.celery_task_always_eager or report_provider is not None:
                execute_spark_run_pipeline(
                    run_id=run_id,
                    tenant_id=tenant_id,
                    job_id=job_id,
                    variant=variant,
                    parent_run_id=parent_run_id,
                    use_live_stores=use_live_stores,
                    settings=cfg,
                    report_provider=report_provider,
                    trace_headers=trace_headers,
                )
            else:
                worker = threading.Thread(
                    target=execute_spark_run_pipeline,
                    kwargs={
                        "run_id": run_id,
                        "tenant_id": tenant_id,
                        "job_id": job_id,
                        "variant": variant,
                        "parent_run_id": parent_run_id,
                        "use_live_stores": use_live_stores,
                        "settings": cfg,
                        "trace_headers": trace_headers,
                    },
                    daemon=True,
                )
                worker.start()
            return

        try:
            run_and_diagnose_task.delay(
                run_id=run_id,
                tenant_id=tenant_id,
                job_id=job_id,
                variant=variant,
                parent_run_id=parent_run_id,
                trace_headers=trace_headers,
            )
        except Exception as exc:
            logger.warning(
                "celery_dispatch_fallback_thread",
                run_id=run_id,
                error=str(exc),
            )
            worker = threading.Thread(
                target=execute_spark_run_pipeline,
                kwargs={
                    "run_id": run_id,
                    "tenant_id": tenant_id,
                    "job_id": job_id,
                    "variant": variant,
                    "parent_run_id": parent_run_id,
                    "use_live_stores": use_live_stores,
                    "settings": cfg,
                    "trace_headers": trace_headers,
                },
                daemon=True,
            )
            worker.start()

    @app.get("/health/live")
    def health_live() -> dict[str, str]:
        """Kubernetes liveness probe: zero downstream or database calls."""
        return {"status": "live"}

    @app.get("/health/ready")
    def health_ready() -> JSONResponse:
        """Kubernetes readiness probe validating core backing stores."""
        if not use_live_stores:
            return JSONResponse(
                status_code=status.HTTP_200_OK,
                content={
                    "status": "ready",
                    "spark_version": "3.5",
                    "llm_mode": cfg.effective_llm_mode,
                    "services": [],
                },
            )
        statuses = check_all_services(cfg)
        core_ok = all(
            s.healthy for s in statuses if s.name in _CORE_READINESS_SERVICES
        )
        code = (
            status.HTTP_200_OK
            if core_ok
            else status.HTTP_503_SERVICE_UNAVAILABLE
        )
        return JSONResponse(
            status_code=code,
            content={
                "status": "ready" if core_ok else "degraded",
                "spark_version": "3.5",
                "llm_mode": cfg.effective_llm_mode,
                "services": [
                    {"name": s.name, "healthy": s.healthy, "detail": s.detail}
                    for s in statuses
                ],
            },
        )

    @app.get("/metrics", response_class=PlainTextResponse)
    def prometheus_metrics() -> PlainTextResponse:
        """Expose Prometheus 0.0.4 text metrics for scraping."""
        return PlainTextResponse(
            content=METRICS.render_prometheus(),
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )

    @app.get("/health")
    def health_check() -> dict[str, Any]:
        """Return API liveness and downstream stack health summary."""
        if not use_live_stores:
            return {
                "status": "ok",
                "spark_version": "3.5",
                "llm_mode": cfg.effective_llm_mode,
                "services": [],
            }
        statuses = check_all_services(cfg)
        all_ok = all(s.healthy for s in statuses)
        return {
            "status": "ok" if all_ok else "degraded",
            "spark_version": "3.5",
            "llm_mode": cfg.effective_llm_mode,
            "services": [
                {"name": s.name, "healthy": s.healthy, "detail": s.detail}
                for s in statuses
            ],
        }

    @app.post("/api/v1/auth/login", response_model=LoginResponse)
    def login(
        request: Request,
        payload: LoginRequest,
        authenticator: AuthDep,
    ) -> LoginResponse:
        """Authenticate username/password (no MFA) and return a Bearer JWT."""
        rate_limiter.enforce(
            scope="login",
            identifier=get_client_ip(request),
            limit=cfg.rate_limit_login_per_min,
            window_seconds=60,
        )
        if cfg.auth_mode.strip().lower() == "cognito_oidc":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Use Amazon Cognito OIDC login flow in cognito_oidc mode."
                ),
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

    @app.post("/api/v1/auth/logout", response_model=LogoutResponse)
    def logout(
        user: CurrentUser,
        authenticator: AuthDep,
    ) -> LogoutResponse:
        """Revoke the caller's JWT server-side via the JTI blocklist."""
        authenticator.revoke_principal(user)
        return LogoutResponse(revoked=True, message="Session token revoked.")

    @app.get("/api/v1/auth/me", response_model=UserPrincipal)
    def auth_me(user: CurrentUser) -> UserPrincipal:
        """Return current authenticated user identity and tenant claim."""
        return user

    @app.get("/api/v1/cluster")
    def get_cluster_info(user: CurrentUser) -> dict[str, Any]:
        """Return live Spark Standalone cluster capacity and job defaults."""
        _ = user
        driver_mem = public_resource_configs.get("spark.driver.memory", "512m")
        exec_mem = public_resource_configs.get("spark.executor.memory", "768m")
        exec_cores = int(
            public_resource_configs.get("spark.executor.cores", "1")
        )
        exec_instances = int(
            public_resource_configs.get("spark.executor.instances", "2")
        )
        master_url = public_resource_configs.get(
            "spark.master", "spark://spark-master:7077"
        )
        fallback: dict[str, Any] = {
            "status": "CONFIGURED",
            "master_url": master_url,
            "spark_version": "3.5",
            "total_workers": exec_instances,
            "alive_workers": exec_instances,
            "total_cores": exec_instances * exec_cores,
            "used_cores": 0,
            "total_memory_mb": exec_instances * 1024,
            "used_memory_mb": 0,
            "driver_memory": driver_mem,
            "executor_memory": exec_mem,
            "executor_cores": exec_cores,
            "executor_instances": exec_instances,
            "workers": [],
        }
        if not use_live_stores:
            return fallback
        try:
            import httpx

            resp = httpx.get(f"{cfg.spark_master_ui_url}/json/", timeout=3.0)
            if resp.status_code != 200:
                return fallback
            data = resp.json()
            raw_workers = data.get("workers", [])
            workers_out: list[dict[str, Any]] = []
            alive_count = 0
            for w in raw_workers:
                if not isinstance(w, dict):
                    continue
                is_alive = str(w.get("state", "")).upper() == "ALIVE"
                if is_alive:
                    alive_count += 1
                workers_out.append(
                    {
                        "id": str(w.get("id", "")),
                        "host": str(w.get("host", "")),
                        "cores": int(w.get("cores", 0)),
                        "cores_used": int(w.get("coresused", 0)),
                        "memory_mb": int(w.get("memory", 0)),
                        "memory_used_mb": int(w.get("memoryused", 0)),
                        "state": str(w.get("state", "UNKNOWN")),
                    }
                )
            return {
                "status": str(data.get("status", "ALIVE")),
                "master_url": str(data.get("url", master_url)),
                "spark_version": "3.5.5",
                "total_workers": len(workers_out),
                "alive_workers": alive_count,
                "total_cores": int(data.get("cores", 0)),
                "used_cores": int(data.get("coresused", 0)),
                "total_memory_mb": int(data.get("memory", 0)),
                "used_memory_mb": int(data.get("memoryused", 0)),
                "driver_memory": driver_mem,
                "executor_memory": exec_mem,
                "executor_cores": exec_cores,
                "executor_instances": exec_instances,
                "workers": workers_out,
            }
        except Exception:
            return fallback

    @app.get("/api/v1/jobs", response_model=list[JobCatalogItem])
    def list_jobs(user: CurrentUser) -> list[JobCatalogItem]:
        """List the curated runnable Apache Spark 3.5 demo job catalog."""
        _ = user
        return [
            JobCatalogItem(
                job_id=spec.job_id,
                title=spec.title,
                domain=spec.domain,
                expected_rules=list(spec.expected_rules),
                expected_bottlenecks=list(spec.expected_bottlenecks),
                doc_anchors=list(spec.doc_anchors),
                baseline_configs=dict(spec.baseline_configs),
                patched_configs=dict(spec.patched_configs),
                resource_configs=dict(public_resource_configs),
            )
            for spec in job_catalog.values()
        ]

    @app.get("/api/v1/runs", response_model=RunsDashboardResponse)
    def list_runs(
        user: CurrentUser,
        limit: Annotated[int, Query(ge=1, le=500)] = 25,
        offset: Annotated[int, Query(ge=0)] = 0,
        job_id: Annotated[str | None, Query()] = None,
    ) -> RunsDashboardResponse:
        """Return KPI aggregates and tenant-scoped recent Spark 3.5 runs."""
        records = list_run_records(
            tenant_id=user.tenant_id,
            limit=limit,
            job_id=job_id,
            offset=offset,
        )
        by_id = {r.run_id: r for r in records}
        latest_baseline_by_job: dict[str, SparkRunRecord] = {}
        for rec in records:
            if (
                rec.variant == "baseline"
                and rec.status == "READY"
                and rec.job_id not in latest_baseline_by_job
            ):
                latest_baseline_by_job[rec.job_id] = rec

        ready = [r for r in records if r.status == "READY"]
        verified_cnt = sum(1 for r in ready if r.verified)
        verified_rate = (
            round((verified_cnt / len(ready)) * 100.0, 1) if ready else 100.0
        )

        speedups: list[float] = []
        total_time_saved_ms = 0.0
        total_core_hours_saved = 0.0
        total_spill_saved_bytes = 0
        optimized_jobs: set[str] = set()
        comparisons_by_run: dict[str, BeforeAfterComparison] = {}

        for rec in records:
            if rec.variant != "patched" or rec.status != "READY":
                continue
            optimized_jobs.add(rec.job_id)
            parent = (
                by_id.get(rec.parent_run_id)
                if rec.parent_run_id
                else latest_baseline_by_job.get(rec.job_id)
            )
            if parent is None:
                continue
            comp = _compute_comparison(parent, rec)
            if comp is None:
                continue
            comparisons_by_run[rec.run_id] = comp
            speedups.append(comp.speedup_ratio)
            if comp.time_saved_ms > 0:
                total_time_saved_ms += comp.time_saved_ms
                _, _, _, cores, _, _, _ = _extract_run_telemetry_fields(parent)
                effective_cores = max(cores, 2)
                total_core_hours_saved += (
                    comp.time_saved_ms / 3_600_000.0
                ) * effective_cores
            spill_delta = (
                comp.baseline_disk_spill_bytes - comp.patched_disk_spill_bytes
            )
            if spill_delta > 0:
                total_spill_saved_bytes += spill_delta

        latest_by_job: dict[str, SparkRunRecord] = {}
        for rec in records:
            if rec.job_id not in latest_by_job and rec.status == "READY":
                latest_by_job[rec.job_id] = rec

        active_bottlenecks: dict[str, int] = {}
        for rec in latest_by_job.values():
            _, _, _, _, _, _, bn_ids = _extract_run_telemetry_fields(rec)
            for bn_id in set(bn_ids):
                active_bottlenecks[bn_id] = active_bottlenecks.get(bn_id, 0) + 1

        avg_speedup = (
            round(sum(speedups) / len(speedups), 2) if speedups else 1.0
        )
        total_cost = round(sum(r.cost_usd for r in records), 6)
        compute_cost_saved = round(
            total_core_hours_saved * _CLOUD_VCPU_HOUR_USD, 4
        )
        return RunsDashboardResponse(
            total_runs=len(records),
            ready_runs=len(ready),
            verified_rate_pct=verified_rate,
            avg_speedup_ratio=avg_speedup,
            total_cost_usd=total_cost,
            total_time_saved_ms=round(total_time_saved_ms, 2),
            total_core_hours_saved=round(total_core_hours_saved, 6),
            estimated_compute_cost_saved_usd=compute_cost_saved,
            total_spill_saved_bytes=total_spill_saved_bytes,
            optimized_jobs_count=len(optimized_jobs),
            active_bottleneck_counts=active_bottlenecks,
            runs=[
                _to_run_summary(r, comparisons_by_run.get(r.run_id))
                for r in records
            ],
        )

    @app.post(
        "/api/v1/runs",
        response_model=TriggerRunResponse,
        status_code=status.HTTP_202_ACCEPTED,
    )
    def trigger_run(
        payload: TriggerRunRequest,
        user: CurrentUser,
    ) -> TriggerRunResponse:
        """Trigger Run & Diagnose on a curated Spark 3.5 workload."""
        rate_limiter.enforce(
            scope="runs",
            identifier=user.tenant_id,
            limit=cfg.rate_limit_runs_per_min,
            window_seconds=60,
        )
        if payload.job_id not in job_catalog:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Unknown Spark 3.5 job_id '{payload.job_id}'.",
            )
        run_id = f"run-{uuid.uuid4().hex[:10]}"
        create_run_record(
            run_id=run_id,
            tenant_id=user.tenant_id,
            job_id=payload.job_id,
            variant=payload.variant,
        )
        _dispatch_run(
            run_id, user.tenant_id, payload.job_id, payload.variant, None
        )
        updated = get_run_record(run_id, tenant_id=user.tenant_id)
        return TriggerRunResponse(
            run_id=run_id,
            job_id=payload.job_id,
            variant=payload.variant,
            status=updated.status if updated else "QUEUED",
            events_url=f"/api/v1/runs/{run_id}/events",
        )

    @app.post(
        "/api/v1/runs/{run_id}/stream-ticket",
        response_model=StreamTicketResponse,
    )
    def create_run_stream_ticket(
        run_id: str,
        user: CurrentUser,
    ) -> StreamTicketResponse:
        """Issue a short-lived single-use SSE stream ticket for a tenant run."""
        rec = get_run_record(run_id, tenant_id=user.tenant_id)
        if rec is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Run '{run_id}' not found.",
            )
        ticket, ttl = ticket_store.issue_ticket(run_id=run_id, principal=user)
        return StreamTicketResponse(
            ticket=ticket,
            expires_in=ttl,
            events_url=f"/api/v1/runs/{run_id}/events?ticket={ticket}",
        )

    @app.get("/api/v1/runs/{run_id}/stages")
    def get_run_stages(
        run_id: str,
        user: CurrentUser,
        page: Annotated[int, Query(ge=1)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 25,
        status_filter: Annotated[str, Query(alias="filter")] = "all",
        q: Annotated[str, Query()] = "",
        sort: Annotated[str, Query()] = "duration_desc",
    ) -> dict[str, Any]:
        """Return paginated, filtered, sorted Spark stages for a run."""
        rec = get_run_record(run_id, tenant_id=user.tenant_id)
        if rec is None or not rec.telemetry_report_json:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Telemetry for run '{run_id}' not found.",
            )
        report = TelemetryReport.model_validate_json(rec.telemetry_report_json)
        if use_live_stores and report.parquet_prefix:
            try:
                return telemetry_get_stages_page(
                    report.application.app_id,
                    report.parquet_prefix,
                    page=page,
                    page_size=page_size,
                    status_filter=status_filter,
                    search=q,
                    sort_by=sort,
                )
            except Exception as exc:
                logger.warning("stages_page_fallback", error=str(exc))

        all_rows = [s.model_dump(mode="json") for s in report.top_stages]
        q_low = q.strip().lower()

        def is_bn(row: dict[str, Any]) -> bool:
            return (
                float(row.get("duration_skew_ratio") or 0) >= 3.0
                or int(row.get("disk_bytes_spilled") or 0) > 0
                or str(row.get("status") or "").upper() == "FAILED"
            )

        counts = {
            "all": len(all_rows),
            "bottlenecks": sum(1 for r in all_rows if is_bn(r)),
            "spill": sum(
                1 for r in all_rows if int(r.get("disk_bytes_spilled") or 0) > 0
            ),
            "skew": sum(
                1
                for r in all_rows
                if float(r.get("duration_skew_ratio") or 0) >= 3.0
            ),
            "failed": sum(
                1
                for r in all_rows
                if str(r.get("status") or "").upper() == "FAILED"
            ),
        }

        filtered = []
        for row in all_rows:
            if status_filter == "bottlenecks" and not is_bn(row):
                continue
            if (
                status_filter == "spill"
                and int(row.get("disk_bytes_spilled") or 0) <= 0
            ):
                continue
            if (
                status_filter == "skew"
                and float(row.get("duration_skew_ratio") or 0) < 3.0
            ):
                continue
            if (
                status_filter == "failed"
                and str(row.get("status") or "").upper() != "FAILED"
            ):
                continue
            if q_low:
                hay = (
                    f"s{row.get('stage_id')} {row.get('stage_name', '')}"
                ).lower()
                if q_low not in hay:
                    continue
            filtered.append(row)

        if sort == "skew_desc":
            filtered.sort(
                key=lambda r: float(r.get("duration_skew_ratio") or 0),
                reverse=True,
            )
        elif sort == "spill_desc":
            filtered.sort(
                key=lambda r: int(r.get("disk_bytes_spilled") or 0),
                reverse=True,
            )
        elif sort == "stage_id_asc":
            filtered.sort(key=lambda r: int(r.get("stage_id") or 0))
        elif sort == "stage_id_desc":
            filtered.sort(
                key=lambda r: int(r.get("stage_id") or 0), reverse=True
            )
        else:
            filtered.sort(
                key=lambda r: float(r.get("duration_ms") or 0), reverse=True
            )

        start = (page - 1) * page_size
        return {
            "app_id": report.application.app_id,
            "page": page,
            "page_size": page_size,
            "total": len(filtered),
            "counts": counts,
            "stages": filtered[start : start + page_size],
        }

    @app.get("/api/v1/runs/{run_id}", response_model=RunDetailResponse)
    def get_run_detail(
        run_id: str,
        user: CurrentUser,
    ) -> RunDetailResponse:
        """Return full Run Diagnosis workspace payload for a tenant run."""
        rec = get_run_record(run_id, tenant_id=user.tenant_id)
        if rec is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Run '{run_id}' not found.",
            )
        telemetry = (
            json.loads(rec.telemetry_report_json)
            if rec.telemetry_report_json
            else None
        )
        diagnosis = (
            json.loads(rec.diagnosis_report_json)
            if rec.diagnosis_report_json
            else None
        )
        traces = json.loads(rec.trace_events_json or "[]")

        comparison: BeforeAfterComparison | None = None
        if rec.parent_run_id:
            parent = get_run_record(rec.parent_run_id, tenant_id=user.tenant_id)
            if parent is not None:
                comparison = _compute_comparison(parent, rec)
        else:
            recent = list_run_records(tenant_id=user.tenant_id, limit=50)
            for child in recent:
                if (
                    child.parent_run_id == rec.run_id
                    and child.status == "READY"
                ):
                    comparison = _compute_comparison(rec, child)
                    break

        return RunDetailResponse(
            run=_to_run_summary(rec),
            telemetry_report=telemetry,
            diagnosis_report=diagnosis,
            trace_events=traces,
            comparison=comparison,
            error_message=rec.error_message,
        )

    @app.get(
        "/api/v1/runs/{run_id}/comparison",
        response_model=RunComparisonResponse,
    )
    def get_run_comparison(
        run_id: str,
        user: CurrentUser,
        compare_with: Annotated[str | None, Query()] = None,
    ) -> RunComparisonResponse:
        """Return before-vs-after telemetry, config, and code comparison."""
        rec = get_run_record(run_id, tenant_id=user.tenant_id)
        if rec is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Run '{run_id}' not found.",
            )

        baseline_rec: SparkRunRecord | None = None
        patched_rec: SparkRunRecord | None = None
        pair_status: Any = "baseline_only"

        if compare_with and compare_with != run_id:
            other = get_run_record(compare_with, tenant_id=user.tenant_id)
            if other is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Comparison run '{compare_with}' not found.",
                )
            if other.job_id != rec.job_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        "Selected runs must belong to the same Spark job "
                        "to compare."
                    ),
                )
            if rec.variant == "baseline" and other.variant == "patched":
                baseline_rec, patched_rec = rec, other
            elif rec.variant == "patched" and other.variant == "baseline":
                baseline_rec, patched_rec = other, rec
            elif rec.created_at <= other.created_at:
                baseline_rec, patched_rec = rec, other
            else:
                baseline_rec, patched_rec = other, rec

            is_direct = (
                patched_rec.parent_run_id == baseline_rec.run_id
                or baseline_rec.parent_run_id == patched_rec.run_id
            )
            pair_status = "direct_pair" if is_direct else "custom_pair"
        else:
            same_job_runs = list_run_records(
                tenant_id=user.tenant_id,
                limit=50,
                job_id=rec.job_id,
            )
            _, _, _, rec_cores, _, _, _ = _extract_run_telemetry_fields(rec)

            def _same_cores(candidate: SparkRunRecord) -> bool:
                if rec_cores <= 0:
                    return True
                _, _, _, cand_cores, _, _, _ = _extract_run_telemetry_fields(
                    candidate
                )
                return cand_cores == rec_cores

            if rec.variant == "patched":
                patched_rec = rec
                if rec.parent_run_id:
                    parent = get_run_record(
                        rec.parent_run_id, tenant_id=user.tenant_id
                    )
                    if parent is not None and _same_cores(parent):
                        baseline_rec = parent
                        pair_status = "direct_pair"
                if baseline_rec is None:
                    fallback_base = next(
                        (
                            r
                            for r in same_job_runs
                            if r.variant == "baseline"
                            and r.status == "READY"
                            and _same_cores(r)
                        ),
                        None,
                    ) or next(
                        (
                            r
                            for r in same_job_runs
                            if r.variant == "baseline" and r.status == "READY"
                        ),
                        None,
                    )
                    if fallback_base is not None:
                        baseline_rec = fallback_base
                        pair_status = (
                            "direct_pair"
                            if rec.parent_run_id == fallback_base.run_id
                            else "latest_job_pair"
                        )
                    else:
                        pair_status = "patched_only"
            else:
                baseline_rec = rec
                direct_child = next(
                    (
                        r
                        for r in same_job_runs
                        if r.parent_run_id == rec.run_id
                        and r.status == "READY"
                        and _same_cores(r)
                    ),
                    None,
                ) or next(
                    (
                        r
                        for r in same_job_runs
                        if r.parent_run_id == rec.run_id and r.status == "READY"
                    ),
                    None,
                )
                if direct_child is not None:
                    patched_rec = direct_child
                    pair_status = "direct_pair"
                else:
                    latest_patched = next(
                        (
                            r
                            for r in same_job_runs
                            if r.variant == "patched"
                            and r.status == "READY"
                            and _same_cores(r)
                        ),
                        None,
                    ) or next(
                        (
                            r
                            for r in same_job_runs
                            if r.variant == "patched" and r.status == "READY"
                        ),
                        None,
                    )
                    if latest_patched is not None:
                        patched_rec = latest_patched
                        pair_status = "latest_job_pair"
                    else:
                        pair_status = "baseline_only"

        comparison: BeforeAfterComparison | None = None
        if baseline_rec is not None and patched_rec is not None:
            comparison = _compute_comparison(baseline_rec, patched_rec)

        return build_run_comparison(
            target_run=rec,
            baseline_rec=baseline_rec,
            patched_rec=patched_rec,
            pair_status=pair_status,
            comparison=comparison,
            baseline_summary_item=(
                _to_run_summary(baseline_rec)
                if baseline_rec is not None
                else None
            ),
            patched_summary_item=(
                _to_run_summary(patched_rec, comparison)
                if patched_rec is not None
                else None
            ),
            job_spec=job_catalog.get(rec.job_id),
            repo_root=cfg.repo_root,
        )

    @app.get("/api/v1/runs/{run_id}/events")
    async def run_events_sse(
        run_id: str,
        ticket: Annotated[str | None, Query()] = None,
        credentials: Annotated[
            HTTPAuthorizationCredentials | None, Depends(_optional_bearer)
        ] = None,
        authenticator: AuthDep = None,  # type: ignore[assignment]
    ) -> EventSourceResponse:
        """Stream live SSE progress using a single-use ticket or Bearer JWT."""
        principal: UserPrincipal
        if ticket:
            principal = ticket_store.consume_ticket(
                ticket=ticket, expected_run_id=run_id
            )
        elif credentials is not None and credentials.credentials:
            principal = authenticator.verify_token(credentials.credentials)
        else:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing SSE stream ticket or Bearer token.",
            )

        rec = get_run_record(run_id, tenant_id=principal.tenant_id)
        if rec is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Run '{run_id}' not found.",
            )

        sse_limiter.acquire(principal.sub)

        async def _guarded_stream() -> AsyncIterator[dict[str, str]]:
            try:
                async for item in stream_run_events(run_id, cfg):
                    yield item
            finally:
                sse_limiter.release(principal.sub)

        return EventSourceResponse(_guarded_stream())

    @app.post(
        "/api/v1/runs/{run_id}/apply-patch",
        response_model=TriggerRunResponse,
        status_code=status.HTTP_202_ACCEPTED,
    )
    def apply_patch_and_rerun(
        run_id: str,
        user: CurrentUser,
    ) -> TriggerRunResponse:
        """Execute Apply Patch & Re-Run linked to the baseline run."""
        rate_limiter.enforce(
            scope="runs",
            identifier=user.tenant_id,
            limit=cfg.rate_limit_runs_per_min,
            window_seconds=60,
        )
        baseline = get_run_record(run_id, tenant_id=user.tenant_id)
        if baseline is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Baseline run '{run_id}' not found.",
            )
        patched_run_id = f"run-{uuid.uuid4().hex[:10]}"
        create_run_record(
            run_id=patched_run_id,
            tenant_id=user.tenant_id,
            job_id=baseline.job_id,
            variant="patched",
            parent_run_id=baseline.run_id,
        )
        _dispatch_run(
            patched_run_id,
            user.tenant_id,
            baseline.job_id,
            "patched",
            baseline.run_id,
        )
        updated = get_run_record(patched_run_id, tenant_id=user.tenant_id)
        return TriggerRunResponse(
            run_id=patched_run_id,
            job_id=baseline.job_id,
            variant="patched",
            parent_run_id=baseline.run_id,
            status=updated.status if updated else "QUEUED",
            events_url=f"/api/v1/runs/{patched_run_id}/events",
        )

    def _build_job_ask_context(
        job_id: str,
        tenant_id: str,
    ) -> dict[str, Any]:
        """Build a compact, tenant-isolated job rollup context for Ask AI."""
        spec = job_catalog[job_id]
        records = list_run_records(
            tenant_id=tenant_id,
            limit=50,
            job_id=job_id,
        )
        by_id = {r.run_id: r for r in records}
        ready_runs = [r for r in records if r.status == "READY"]
        failed_runs = [r for r in records if r.status == "FAILED"]

        latest_baseline = next(
            (r for r in ready_runs if r.variant == "baseline"),
            None,
        )
        latest_patched = next(
            (r for r in ready_runs if r.variant == "patched"),
            None,
        )

        best_comparison: dict[str, Any] | None = None
        if latest_patched is not None:
            parent = (
                by_id.get(latest_patched.parent_run_id)
                if latest_patched.parent_run_id
                else latest_baseline
            )
            if parent is not None:
                comp = _compute_comparison(parent, latest_patched)
                if comp is not None:
                    best_comparison = comp.model_dump(mode="json")

        bn_counts: dict[str, int] = {}
        latest_patch_changes: list[dict[str, Any]] = []
        for rec in ready_runs[:10]:
            _, _, _, _, _, _, bn_ids = _extract_run_telemetry_fields(rec)
            for bn_id in set(bn_ids):
                bn_counts[bn_id] = bn_counts.get(bn_id, 0) + 1
            if not latest_patch_changes and rec.diagnosis_report_json:
                try:
                    diag = json.loads(rec.diagnosis_report_json)
                    patch = diag.get("patch") or {}
                    changes = patch.get("config_changes") or []
                    if isinstance(changes, list) and changes:
                        latest_patch_changes = changes[:5]
                except Exception:
                    pass

        recurring_bns = [
            bn
            for bn, _ in sorted(
                bn_counts.items(), key=lambda item: item[1], reverse=True
            )
        ]

        def _brief_run(rec: SparkRunRecord | None) -> dict[str, Any] | None:
            if rec is None:
                return None
            (
                _,
                cpu_eff,
                gc_pct,
                _,
                finding_cnt,
                top_bn,
                _,
            ) = _extract_run_telemetry_fields(rec)
            return {
                "run_id": rec.run_id,
                "variant": rec.variant,
                "status": rec.status,
                "duration_ms": rec.duration_ms,
                "disk_spill_bytes": rec.disk_spill_bytes,
                "cpu_efficiency_pct": cpu_eff,
                "gc_overhead_pct": gc_pct,
                "finding_count": finding_cnt,
                "top_bottleneck": top_bn,
                "verified": rec.verified,
            }

        config_diff_keys = sorted(
            key
            for key, val in spec.patched_configs.items()
            if spec.baseline_configs.get(key) != val
        )

        return {
            "job_id": spec.job_id,
            "title": spec.title,
            "domain": spec.domain,
            "expected_rules": list(spec.expected_rules),
            "expected_bottlenecks": list(spec.expected_bottlenecks),
            "doc_anchors": list(spec.doc_anchors),
            "baseline_configs": dict(spec.baseline_configs),
            "patched_configs": dict(spec.patched_configs),
            "config_diff_keys": config_diff_keys,
            "total_runs": len(records),
            "ready_runs": len(ready_runs),
            "failed_runs": len(failed_runs),
            "recurring_bottlenecks": recurring_bns,
            "latest_baseline": _brief_run(latest_baseline),
            "latest_patched": _brief_run(latest_patched),
            "best_comparison": best_comparison,
            "latest_patch_changes": latest_patch_changes,
        }

    @app.post("/api/v1/ask-ai", response_model=AskAIResponse)
    def ask_ai(
        payload: AskAIRequest,
        user: CurrentUser,
    ) -> AskAIResponse:
        """Answer a Job-level, Run-level, or Fleet Spark 3.5 question."""
        rate_limiter.enforce(
            scope="ask_ai",
            identifier=user.tenant_id,
            limit=cfg.rate_limit_ask_ai_per_min,
            window_seconds=60,
        )
        run_ctx: dict[str, Any] | None = None
        resolved_job_id: str | None = payload.job_id

        if payload.run_id:
            rec = get_run_record(payload.run_id, tenant_id=user.tenant_id)
            if rec is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Run '{payload.run_id}' not found.",
                )
            resolved_job_id = resolved_job_id or rec.job_id

            comp_dict: dict[str, Any] | None = None
            if rec.parent_run_id:
                parent = get_run_record(
                    rec.parent_run_id, tenant_id=user.tenant_id
                )
                if parent is not None:
                    comp = _compute_comparison(parent, rec)
                    if comp is not None:
                        comp_dict = comp.model_dump(mode="json")
            else:
                recent_same_job = list_run_records(
                    tenant_id=user.tenant_id,
                    limit=25,
                    job_id=rec.job_id,
                )
                for child in recent_same_job:
                    if (
                        child.parent_run_id == rec.run_id
                        and child.status == "READY"
                    ):
                        comp = _compute_comparison(rec, child)
                        if comp is not None:
                            comp_dict = comp.model_dump(mode="json")
                        break

            run_ctx = {
                "run_id": rec.run_id,
                "job_id": rec.job_id,
                "variant": rec.variant,
                "status": rec.status,
                "duration_ms": rec.duration_ms,
                "disk_spill_bytes": rec.disk_spill_bytes,
                "telemetry": (
                    json.loads(rec.telemetry_report_json)
                    if rec.telemetry_report_json
                    else {}
                ),
                "diagnosis": (
                    json.loads(rec.diagnosis_report_json)
                    if rec.diagnosis_report_json
                    else {}
                ),
                "comparison": comp_dict,
            }

        job_ctx: dict[str, Any] | None = None
        if resolved_job_id is not None:
            if resolved_job_id not in job_catalog:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Unknown Spark 3.5 job_id '{resolved_job_id}'.",
                )
            job_ctx = _build_job_ask_context(
                job_id=resolved_job_id,
                tenant_id=user.tenant_id,
            )
        elif payload.scope == "current_job":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "job_id (or run_id) is required when scope is "
                    "'current_job'."
                ),
            )

        stored_run_id = (
            payload.run_id if payload.scope == "current_run" else None
        )
        stored_job_id = (
            resolved_job_id
            if payload.scope in ("current_run", "current_job")
            else None
        )

        prior_records = list_ask_ai_messages(
            tenant_id=user.tenant_id,
            username=user.username,
            scope=payload.scope,
            run_id=stored_run_id,
            job_id=stored_job_id,
            limit=12,
        )
        conversation_history: list[dict[str, str]] = []
        for msg in prior_records[-6:]:
            parsed_resp = _parse_json_dict(msg.response_json)
            gr = parsed_resp.get("guardrail")
            if isinstance(gr, dict) and gr.get("status") == "blocked":
                continue
            ans_text = str(parsed_resp.get("answer") or "")
            if ans_text:
                conversation_history.append(
                    {
                        "question": msg.question,
                        "answer": ans_text,
                    }
                )

        response = ask_assistant.answer(
            request=payload,
            tenant_id=user.tenant_id,
            run_context=run_ctx,
            job_context=job_ctx,
            conversation_history=conversation_history,
            use_live_stores=use_live_stores,
        )

        save_ask_ai_message(
            tenant_id=user.tenant_id,
            username=user.username,
            scope=payload.scope,
            run_id=stored_run_id,
            job_id=stored_job_id,
            question=payload.question,
            response_json=response.model_dump_json(),
        )
        return response

    @app.get("/api/v1/ask-ai/history", response_model=AskAIHistoryResponse)
    def get_ask_ai_history(
        user: CurrentUser,
        scope: Annotated[str | None, Query()] = None,
        run_id: Annotated[str | None, Query()] = None,
        job_id: Annotated[str | None, Query()] = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> AskAIHistoryResponse:
        """Return persisted Ask AI turns for the active tenant/user scope."""
        records = list_ask_ai_messages(
            tenant_id=user.tenant_id,
            username=user.username,
            scope=scope,
            run_id=run_id,
            job_id=job_id,
            limit=limit,
        )
        items = [
            AskAIHistoryItem(
                message_id=r.message_id,
                scope=r.scope,
                run_id=r.run_id,
                job_id=r.job_id,
                question=r.question,
                response=_parse_json_dict(r.response_json),
                created_at=r.created_at,
            )
            for r in records
        ]
        return AskAIHistoryResponse(
            scope=scope,
            run_id=run_id,
            job_id=job_id,
            items=items,
        )

    @app.post(
        "/api/v1/ask-ai/history/clear",
        response_model=AskAIClearHistoryResponse,
    )
    def clear_ask_ai_history(
        payload: AskAIClearHistoryRequest,
        user: CurrentUser,
    ) -> AskAIClearHistoryResponse:
        """Clear persisted Ask AI turns for the requested scope."""
        cleared = clear_ask_ai_messages(
            tenant_id=user.tenant_id,
            username=user.username,
            scope=payload.scope,
            run_id=payload.run_id,
            job_id=payload.job_id,
        )
        return AskAIClearHistoryResponse(cleared=cleared)

    # ------------------------------------------------------------------
    # Strictly Read-Only Architecture Explorer Endpoints (GET ONLY)
    # ------------------------------------------------------------------
    @app.get("/api/v1/architecture/overview")
    def architecture_overview(user: CurrentUser) -> dict[str, Any]:
        """Return strictly read-only 5-stage pipeline architecture summary."""
        _ = user
        return {
            "read_only": True,
            "spark_version": "3.5",
            "eval_framework": "pydantic-evals",
            "stages": [
                {
                    "id": "telemetry",
                    "name": "Spark Telemetry & DuckDB",
                    "engine": "PyArrow Parquet + DuckDB + Presidio",
                    "mcp_server": "telemetry-mcp",
                },
                {
                    "id": "ontology",
                    "name": "LinkML + PySHACL Ontology KG",
                    "engine": "Neo4j 5.x CE (:Ontology_*)",
                    "mcp_server": "ontology-mcp",
                },
                {
                    "id": "memory",
                    "name": "Bi-Temporal Graph Memory",
                    "engine": "graphiti-core + PostgreSQL playbooks",
                    "mcp_server": "memory-mcp",
                },
                {
                    "id": "rag",
                    "name": "Spark 3.5 Hybrid RAG",
                    "engine": "Qdrant BGE Dense + BM25 + RRF + Reranker",
                    "mcp_server": "spark-docs-mcp",
                },
                {
                    "id": "swarm",
                    "name": "LangGraph 7-Agent Swarm + Critic",
                    "engine": "LangGraph + LiteLLM + Pydantic Evals",
                    "models": {
                        "fast": cfg.llm_fast_model,
                        "reasoning": cfg.llm_reasoning_model,
                    },
                },
            ],
        }

    @app.get("/api/v1/architecture/telemetry-schema")
    def architecture_telemetry_schema(user: CurrentUser) -> dict[str, Any]:
        """Read-only Event Telemetry blueprint (tables and SQL rules)."""
        _ = user
        return get_telemetry_component_blueprint()

    @app.get("/api/v1/architecture/duckdb/{run_id}")
    def architecture_duckdb_inspector(
        run_id: str,
        user: CurrentUser,
    ) -> dict[str, Any]:
        """Read-only DuckDB telemetry, SQL DAG, and stage quantile inspector."""
        rec = get_run_record(run_id, tenant_id=user.tenant_id)
        if rec is None or not rec.telemetry_report_json:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Telemetry for run '{run_id}' not found.",
            )
        report = TelemetryReport.model_validate_json(rec.telemetry_report_json)
        sql_plans: dict[str, Any] = {"executions": [], "plan_nodes": []}
        timeline: dict[str, Any] = {
            "stages": [],
            "task_duration_quantiles": [],
        }
        skew: dict[str, Any] = {"stages": []}
        executors: dict[str, Any] = {"workers": []}
        catalog_tables: list[dict[str, Any]] | None = None
        if use_live_stores and report.parquet_prefix:
            try:
                sql_plans = telemetry_get_sql_plans(
                    report.application.app_id, report.parquet_prefix
                )
                timeline = telemetry_get_stage_timeline(
                    report.application.app_id, report.parquet_prefix
                )
                skew = telemetry_get_stage_skew(
                    report.application.app_id, report.parquet_prefix
                )
                executors = telemetry_get_executor_metrics(
                    report.application.app_id, report.parquet_prefix
                )
                catalog_tables = telemetry_get_table_catalog(
                    report.application.app_id,
                    report.parquet_prefix,
                    sample_limit=5,
                    settings=cfg,
                )
            except Exception as exc:
                logger.warning("duckdb_inspector_fallback", error=str(exc))

        if catalog_tables is None:
            catalog_tables = build_duckdb_table_catalog_fallback(report)

        enriched_findings = [
            {
                **f.model_dump(mode="json"),
                "source_tables": RULE_SOURCE_TABLES.get(
                    f.rule_id, ["tasks", "stages"]
                ),
            }
            for f in report.findings
        ]

        return {
            "read_only": True,
            "run_id": run_id,
            "app_id": report.application.app_id,
            "job_id": rec.job_id,
            "variant": rec.variant,
            "parquet_prefix": report.parquet_prefix,
            "application": report.application.model_dump(mode="json"),
            "efficiency": report.efficiency.model_dump(mode="json"),
            "scrub_audit": report.scrub_audit.model_dump(mode="json"),
            "failure_count": report.failure_count,
            "findings": enriched_findings,
            "catalog_tables": catalog_tables,
            "top_stages": [
                s.model_dump(mode="json") for s in report.top_stages
            ],
            "sql_plans": sql_plans,
            "timeline": timeline,
            "skew": skew,
            "executors": executors,
        }

    @app.get("/api/v1/architecture/ontology")
    def architecture_ontology_inspector(user: CurrentUser) -> dict[str, Any]:
        """Read-only Spark 3.5 LinkML/PySHACL/Neo4j ontology inspector."""
        _ = user
        return ontology_get_graph_snapshot(use_neo4j=use_live_stores)

    @app.get("/api/v1/architecture/memory")
    async def architecture_memory_inspector(
        user: CurrentUser,
        q: Annotated[str, Query(max_length=200)] = "baseline patched",
    ) -> dict[str, Any]:
        """Read-only tenant-scoped Graphiti bi-temporal memory inspector."""
        facts_res: dict[str, Any] = {"facts": [], "source": "offline"}
        if use_live_stores:
            facts_res = await memory_search_job_history(
                group_id=user.tenant_id,
                query=q,
                limit=15,
                settings=cfg,
            )
        playbooks = memory_list_playbooks(group_id=user.tenant_id, limit=10)
        return {
            "read_only": True,
            "tenant_id": user.tenant_id,
            "query": q,
            "source": facts_res.get("source", "offline"),
            "facts": facts_res.get("facts", []),
            "playbooks": playbooks.get("playbooks", []),
        }

    @app.get("/api/v1/architecture/rag")
    def architecture_rag_inspector(
        user: CurrentUser,
        q: Annotated[
            str, Query(min_length=2, max_length=256)
        ] = "spark.sql.adaptive.skewJoin.enabled",
        top_k: Annotated[int, Query(ge=1, le=10)] = 5,
    ) -> dict[str, Any]:
        """Read-only Qdrant Spark 3.5 hybrid RAG search preview inspector."""
        _ = user
        if not use_live_stores:
            return {
                "read_only": True,
                "spark_version": "3.5",
                "query": q,
                "fusion": "RRF (Dense BGE + BM25 Sparse + BGE Reranker)",
                "citations": [],
            }
        res = spark_docs_hybrid_search(query=q, top_k=top_k)
        return {
            "read_only": True,
            "spark_version": "3.5",
            "query": q,
            "fusion": "RRF (Dense BGE + BM25 Sparse + BGE Reranker)",
            "citations": res.get("citations", []),
        }

    @app.get("/api/v1/architecture/swarm/{run_id}")
    def architecture_swarm_inspector(
        run_id: str,
        user: CurrentUser,
    ) -> dict[str, Any]:
        """Read-only LangGraph swarm topology and trace inspector."""
        rec = get_run_record(run_id, tenant_id=user.tenant_id)
        if rec is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Run '{run_id}' not found.",
            )
        return {
            "read_only": True,
            "run_id": run_id,
            "status": rec.status,
            "verified": rec.verified,
            "critic_retries": rec.critic_retries,
            "cost_usd": rec.cost_usd,
            "total_tokens": rec.total_tokens,
            "eval_framework": "pydantic-evals",
            "topology": _SWARM_TOPOLOGY,
            "trace_events": json.loads(rec.trace_events_json or "[]"),
        }

    # ------------------------------------------------------------------
    # Strictly Read-Only Evals Scorecard Endpoints (GET ONLY)
    # ------------------------------------------------------------------
    def _scorecard_rank(sc: EvalScorecard) -> tuple[int, datetime]:
        has_domain_schema = int(
            any(layer.layer_id.startswith("D") for layer in sc.layers)
        )
        ts = (
            sc.created_at.replace(tzinfo=UTC)
            if sc.created_at.tzinfo is None
            else sc.created_at
        )
        return (has_domain_schema, ts)

    @app.get("/api/v1/evals/latest")
    def evals_latest(user: CurrentUser) -> dict[str, Any]:
        """Return latest read-only 8-domain Pydantic Evals scorecard."""
        _ = user
        db_scorecard = get_latest_eval_scorecard()
        file_scorecard: EvalScorecard | None = None
        file_path = cfg.repo_root / "data" / "evals" / "latest_scorecard.json"
        if file_path.exists():
            try:
                file_scorecard = EvalScorecard.model_validate_json(
                    file_path.read_text(encoding="utf-8")
                )
            except Exception as exc:
                logger.warning(
                    "eval_scorecard_file_parse_failed", error=str(exc)
                )

        candidates = [
            sc for sc in (db_scorecard, file_scorecard) if sc is not None
        ]
        scorecard = max(candidates, key=_scorecard_rank) if candidates else None
        if (
            scorecard is not None
            and file_scorecard is not None
            and scorecard.run_id == file_scorecard.run_id
            and (
                db_scorecard is None
                or db_scorecard.run_id != file_scorecard.run_id
            )
        ):
            try:
                save_eval_scorecard(file_scorecard)
            except Exception as exc:
                logger.warning("eval_scorecard_db_sync_failed", error=str(exc))

        return {
            "read_only": True,
            "eval_framework": "pydantic-evals",
            "scorecard": (
                scorecard.model_dump(mode="json") if scorecard else None
            ),
        }

    @app.get("/api/v1/evals/golden")
    def evals_golden_dataset(user: CurrentUser) -> dict[str, Any]:
        """Return read-only Golden Spark 3.5 incident benchmark cases."""
        _ = user
        golden_path = (
            cfg.repo_root / "evals" / "golden" / "spark_35_golden.jsonl"
        )
        cases: list[dict[str, Any]] = []
        if golden_path.exists():
            for line in golden_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    cases.append(json.loads(line))
        return {
            "read_only": True,
            "spark_version": "3.5",
            "case_count": len(cases),
            "cases": cases,
        }

    static_root = (cfg.repo_root / "frontend" / "out").resolve()
    if (static_root / "index.html").is_file():
        reserved_prefixes = (
            "api",
            "health",
            "docs",
            "redoc",
            "openapi.json",
            "metrics",
        )

        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_static_ui(full_path: str) -> FileResponse:
            """Serve static Next.js export assets from ``frontend/out``."""
            cleaned = full_path.strip("/")
            first_seg = cleaned.split("/", 1)[0]
            if first_seg in reserved_prefixes:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Not found.",
                )
            candidate = (static_root / cleaned).resolve()
            if not candidate.is_relative_to(static_root):
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Not found.",
                )
            if candidate.is_file():
                is_immutable = cleaned.startswith("_next/static/")
                headers = (
                    {"Cache-Control": "public, max-age=31536000, immutable"}
                    if is_immutable
                    else {"Cache-Control": "no-store, must-revalidate"}
                )
                return FileResponse(candidate, headers=headers)
            if cleaned.startswith("_next/static/"):
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Static asset not found.",
                )
            index_file = (candidate / "index.html").resolve()
            if index_file.is_relative_to(static_root) and index_file.is_file():
                return FileResponse(
                    index_file,
                    headers={"Cache-Control": "no-store, must-revalidate"},
                )
            not_found_page = static_root / "404.html"
            if not_found_page.is_file():
                return FileResponse(
                    not_found_page, status_code=status.HTTP_404_NOT_FOUND
                )
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Not found.",
            )

    return app


def get_asgi_app() -> FastAPI:
    """Factory entry point for Uvicorn (``optz_spark.api.app:get_asgi_app``)."""
    return create_app()
