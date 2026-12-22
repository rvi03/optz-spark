"""Shared API runtime state, bounded LRU cache, and run summary helpers."""

from __future__ import annotations

import json
import threading
import time
import uuid
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, Request
from fastapi.security import HTTPBearer

from optz_spark.agents.ask_ai import SparkAskAIAssistant
from optz_spark.api.schemas import BeforeAfterComparison, RunSummaryItem
from optz_spark.api.security_middleware import (
    SlidingWindowRateLimiter,
    SSEConcurrencyLimiter,
)
from optz_spark.auth.jwt_auth import (
    JWTAuthenticator,
    SSEStreamTicketStore,
    TokenRevocationStore,
    UserPrincipal,
    get_authenticator,
    get_current_user,
)
from optz_spark.config import Settings
from optz_spark.db.models import SparkRunRecord
from optz_spark.db.repository import (
    create_run_record,
    get_run_record,
    list_run_records,
)
from optz_spark.logging_utils import get_logger
from optz_spark.observability.tracing import inject_trace_headers
from optz_spark.worker.tasks import (
    ReportProvider,
    execute_spark_run_pipeline,
    run_and_diagnose_task,
)

logger = get_logger(__name__)

CLOUD_VCPU_HOUR_USD: float = 0.085
TELEMETRY_SUMMARY_CACHE_MAXSIZE: int = 512

optional_bearer = HTTPBearer(auto_error=False)
CurrentUser = Annotated[UserPrincipal, Depends(get_current_user)]
AuthDep = Annotated[JWTAuthenticator, Depends(get_authenticator)]

TelemetrySummaryTuple = tuple[
    int,
    float | None,
    float | None,
    int,
    int,
    str | None,
    list[str],
]


class BoundedLRUCache[K, V]:
    """Thread-safe, fixed-capacity LRU cache backed by OrderedDict."""

    def __init__(self, maxsize: int = 512) -> None:
        """Initialize the bounded LRU cache.

        Args:
            maxsize: Maximum number of entries retained before evicting the
                least-recently-used key. Must be at least 1.
        """
        if maxsize < 1:
            raise ValueError("maxsize must be >= 1")
        self._maxsize = maxsize
        self._lock = threading.Lock()
        self._store: OrderedDict[K, V] = OrderedDict()

    @property
    def maxsize(self) -> int:
        """Return configured capacity limit."""
        return self._maxsize

    def get(self, key: K) -> V | None:
        """Retrieve a value and mark it as most-recently-used.

        Args:
            key: Cache key to look up.

        Returns:
            Cached value if present, otherwise None.
        """
        with self._lock:
            value = self._store.get(key)
            if value is not None:
                self._store.move_to_end(key)
            return value

    def put(self, key: K, value: V) -> None:
        """Insert or update an entry, evicting the oldest entry if full.

        Args:
            key: Cache key to insert.
            value: Value to associate with the key.
        """
        with self._lock:
            if key in self._store:
                self._store.move_to_end(key)
                self._store[key] = value
                return
            self._store[key] = value
            while len(self._store) > self._maxsize:
                self._store.popitem(last=False)

    def clear(self) -> None:
        """Remove all entries from the cache."""
        with self._lock:
            self._store.clear()

    def __len__(self) -> int:
        """Return current number of cached entries."""
        with self._lock:
            return len(self._store)

    def __contains__(self, key: object) -> bool:
        """Return True if key is present in the cache."""
        with self._lock:
            return key in self._store


TELEMETRY_SUMMARY_CACHE: BoundedLRUCache[
    tuple[str, str, str | None], TelemetrySummaryTuple
] = BoundedLRUCache(maxsize=TELEMETRY_SUMMARY_CACHE_MAXSIZE)


@dataclass
class ApiRuntime:
    """Container for FastAPI app-scoped services and dispatch hooks."""

    settings: Settings
    use_live_stores: bool
    use_celery_dispatch: bool
    job_catalog: dict[str, Any]
    public_resource_configs: dict[str, str]
    ask_assistant: SparkAskAIAssistant
    revocation_store: TokenRevocationStore
    ticket_store: SSEStreamTicketStore
    authenticator: JWTAuthenticator
    rate_limiter: SlidingWindowRateLimiter
    sse_limiter: SSEConcurrencyLimiter
    report_provider: ReportProvider | None = None
    dispatcher: Callable[..., None] | None = None

    def dispatch_run(
        self,
        run_id: str,
        tenant_id: str,
        job_id: str,
        variant: str,
        parent_run_id: str | None,
    ) -> None:
        """Dispatch a Spark run through Celery, local thread, or custom hook.

        Args:
            run_id: Unique run identifier.
            tenant_id: Owning tenant identifier.
            job_id: Curated Spark job identifier.
            variant: Run variant (``baseline`` or ``patched``).
            parent_run_id: Optional parent baseline run identifier.
        """
        trace_headers = inject_trace_headers()
        if self.dispatcher is not None:
            self.dispatcher(run_id, tenant_id, job_id, variant, parent_run_id)
            return

        if self.report_provider is not None or not self.use_celery_dispatch:
            if (
                self.settings.celery_task_always_eager
                or self.report_provider is not None
            ):
                execute_spark_run_pipeline(
                    run_id=run_id,
                    tenant_id=tenant_id,
                    job_id=job_id,
                    variant=variant,
                    parent_run_id=parent_run_id,
                    use_live_stores=self.use_live_stores,
                    settings=self.settings,
                    report_provider=self.report_provider,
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
                        "use_live_stores": self.use_live_stores,
                        "settings": self.settings,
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
                    "use_live_stores": self.use_live_stores,
                    "settings": self.settings,
                    "trace_headers": trace_headers,
                },
                daemon=True,
            )
            worker.start()

    def ensure_default_startup_run(self) -> None:
        """Guarantee every curated Spark job has a READY baseline on boot."""
        if not self.use_live_stores or not self.job_catalog:
            return
        cfg = self.settings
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
            job_id for job_id in self.job_catalog if job_id not in covered_jobs
        ]
        if not missing_jobs:
            return

        def _seed_baselines_in_background() -> None:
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
                    self.dispatch_run(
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

    def close(self) -> None:
        """Release resources owned by this runtime instance."""
        self.revocation_store.close()
        self.ticket_store.close()
        self.rate_limiter.close()
        self.sse_limiter.close()
        self.ask_assistant.close()


def get_runtime(request: Request) -> ApiRuntime:
    """Resolve the active ApiRuntime container from FastAPI app state.

    Args:
        request: Incoming FastAPI request.

    Returns:
        Active ApiRuntime instance.
    """
    runtime: ApiRuntime = request.app.state.runtime
    return runtime


RuntimeDep = Annotated[ApiRuntime, Depends(get_runtime)]


def parse_json_dict(raw: str | None) -> dict[str, Any]:
    """Decode a JSON object string into a dictionary, or empty on error.

    Args:
        raw: Optional serialized JSON string.

    Returns:
        Decoded dictionary or empty dict on invalid input.
    """
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (json.JSONDecodeError, TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def extract_run_telemetry_fields(rec: SparkRunRecord) -> TelemetrySummaryTuple:
    """Extract compact telemetry and bottleneck metadata from a run record.

    Uses a bounded, thread-safe LRU cache for terminal run states.

    Args:
        rec: SQLAlchemy SparkRunRecord instance.

    Returns:
        Tuple of (shuffle_write_bytes, cpu_eff_pct, gc_pct, executor_cores,
        finding_count, top_bottleneck, bottleneck_ids).
    """
    cache_key = (
        rec.run_id,
        rec.status,
        rec.completed_at.isoformat() if rec.completed_at else None,
    )
    if rec.status in {"READY", "FAILED"}:
        cached = TELEMETRY_SUMMARY_CACHE.get(cache_key)
        if cached is not None:
            return cached

    telemetry = parse_json_dict(rec.telemetry_report_json)
    diagnosis = parse_json_dict(rec.diagnosis_report_json)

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
    result: TelemetrySummaryTuple = (
        shuffle_write,
        cpu_eff,
        gc_pct,
        executor_cores,
        finding_count,
        top_bottleneck,
        bottleneck_ids,
    )
    if rec.status in {"READY", "FAILED"}:
        TELEMETRY_SUMMARY_CACHE.put(cache_key, result)
    return result


def to_run_summary(
    rec: SparkRunRecord,
    comparison: BeforeAfterComparison | None = None,
) -> RunSummaryItem:
    """Convert a database SparkRunRecord into a RunSummaryItem DTO.

    Args:
        rec: SQLAlchemy run record.
        comparison: Optional before/after comparison metrics.

    Returns:
        Populated RunSummaryItem schema.
    """
    (
        shuffle_write,
        cpu_eff,
        gc_pct,
        executor_cores,
        finding_count,
        top_bottleneck,
        _,
    ) = extract_run_telemetry_fields(rec)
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


def compute_comparison(
    baseline: SparkRunRecord, patched: SparkRunRecord
) -> BeforeAfterComparison | None:
    """Compute speedup and disk-spill reduction between baseline and patched.

    Args:
        baseline: Baseline SparkRunRecord.
        patched: Patched SparkRunRecord.

    Returns:
        BeforeAfterComparison or None when durations are non-positive.
    """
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
