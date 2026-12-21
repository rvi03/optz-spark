"""Request and response Pydantic v2 schemas for the Optz-Spark REST API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    """Username and password credentials (no MFA)."""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=256)


class LoginResponse(BaseModel):
    """JWT access token response for authenticated SaaS sessions."""

    model_config = ConfigDict(extra="forbid")

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    username: str
    tenant_id: str
    auth_mode: str


class LogoutResponse(BaseModel):
    """Confirmation returned after server-side JWT revocation."""

    model_config = ConfigDict(extra="forbid")

    revoked: bool = True
    message: str = "Session token revoked."


class StreamTicketResponse(BaseModel):
    """Short-lived single-use SSE stream ticket response."""

    model_config = ConfigDict(extra="forbid")

    ticket: str
    expires_in: int
    events_url: str


class JobCatalogItem(BaseModel):
    """Curated runnable Spark 3.5 workload catalog entry."""

    model_config = ConfigDict(extra="forbid")

    job_id: str
    title: str
    domain: str
    expected_rules: list[str]
    expected_bottlenecks: list[str]
    doc_anchors: list[str]
    baseline_configs: dict[str, str]
    patched_configs: dict[str, str]
    resource_configs: dict[str, str] = Field(default_factory=dict)


class TriggerRunRequest(BaseModel):
    """Payload for one-click Run & Diagnose on a curated Spark 3.5 job."""

    model_config = ConfigDict(extra="forbid")

    job_id: str = Field(min_length=1, max_length=128)
    variant: Literal["baseline", "patched"] = "baseline"


class TriggerRunResponse(BaseModel):
    """Accepted run metadata with SSE stream endpoint URL."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    job_id: str
    variant: str
    parent_run_id: str | None = None
    status: str
    events_url: str


class BeforeAfterComparison(BaseModel):
    """Measured runtime and disk spill speedup comparing baseline vs patched."""

    model_config = ConfigDict(extra="forbid")

    baseline_run_id: str
    patched_run_id: str
    baseline_duration_ms: float
    patched_duration_ms: float
    speedup_ratio: float
    time_saved_ms: float
    time_saved_pct: float
    baseline_disk_spill_bytes: int
    patched_disk_spill_bytes: int
    spill_reduction_pct: float


class RunSummaryItem(BaseModel):
    """Compact run row with telemetry and speedup metrics for Jobs views."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    job_id: str
    variant: str
    parent_run_id: str | None = None
    status: str
    stage_message: str
    app_id: str | None = None
    duration_ms: float = 0.0
    disk_spill_bytes: int = 0
    shuffle_write_bytes: int = 0
    cpu_efficiency_pct: float | None = None
    gc_overhead_pct: float | None = None
    executor_cores: int = 0
    finding_count: int = 0
    top_bottleneck: str | None = None
    speedup_ratio: float | None = None
    time_saved_ms: float = 0.0
    verified: bool = False
    cost_usd: float = 0.0
    total_tokens: int = 0
    created_at: datetime
    completed_at: datetime | None = None


class RunsDashboardResponse(BaseModel):
    """Executive savings aggregates plus tenant-scoped recent Spark runs."""

    model_config = ConfigDict(extra="forbid")

    total_runs: int
    ready_runs: int
    verified_rate_pct: float
    avg_speedup_ratio: float
    total_cost_usd: float
    total_time_saved_ms: float = 0.0
    total_core_hours_saved: float = 0.0
    estimated_compute_cost_saved_usd: float = 0.0
    total_spill_saved_bytes: int = 0
    optimized_jobs_count: int = 0
    active_bottleneck_counts: dict[str, int] = Field(default_factory=dict)
    runs: list[RunSummaryItem]


class RunDetailResponse(BaseModel):
    """Full Run Diagnosis workspace payload across all tabs."""

    model_config = ConfigDict(extra="forbid")

    run: RunSummaryItem
    telemetry_report: dict[str, Any] | None = None
    diagnosis_report: dict[str, Any] | None = None
    trace_events: list[dict[str, Any]] = Field(default_factory=list)
    comparison: BeforeAfterComparison | None = None
    error_message: str | None = None


class AskAIHistoryItem(BaseModel):
    """Single persisted Ask AI conversation entry."""

    model_config = ConfigDict(extra="forbid")

    message_id: str
    scope: str
    run_id: str | None = None
    job_id: str | None = None
    question: str
    response: dict[str, Any]
    created_at: datetime


class AskAIHistoryResponse(BaseModel):
    """Chronological list of persisted Ask AI turns for a scope."""

    model_config = ConfigDict(extra="forbid")

    scope: str | None = None
    run_id: str | None = None
    job_id: str | None = None
    items: list[AskAIHistoryItem] = Field(default_factory=list)


class AskAIClearHistoryRequest(BaseModel):
    """Request body for clearing persisted Ask AI history in a scope."""

    model_config = ConfigDict(extra="forbid")

    scope: Literal["current_run", "current_job", "all_history"] | None = None
    run_id: str | None = None
    job_id: str | None = None


class AskAIClearHistoryResponse(BaseModel):
    """Result of clearing persisted Ask AI turns."""

    model_config = ConfigDict(extra="forbid")

    cleared: int


class ComparisonConfigItem(BaseModel):
    """Single Spark 3.5 config diff row comparing before vs after values."""

    model_config = ConfigDict(extra="forbid")

    config_key: str
    before_value: str | None = None
    after_value: str
    scope: str = "RUNTIME"
    rationale: str = ""
    doc_anchor: str | None = None
    source: Literal["ai_patch", "applied_runtime", "catalog_preset"] = (
        "ai_patch"
    )


class ComparisonMetrics(BaseModel):
    """Measured before-vs-after execution, spill, shuffle, CPU, and GC delta."""

    model_config = ConfigDict(extra="forbid")

    baseline_duration_ms: float | None = None
    patched_duration_ms: float | None = None
    speedup_ratio: float | None = None
    time_saved_ms: float | None = None
    time_saved_pct: float | None = None
    baseline_disk_spill_bytes: int | None = None
    patched_disk_spill_bytes: int | None = None
    spill_reduction_pct: float | None = None
    baseline_memory_spill_bytes: int | None = None
    patched_memory_spill_bytes: int | None = None
    baseline_shuffle_write_bytes: int | None = None
    patched_shuffle_write_bytes: int | None = None
    shuffle_reduction_pct: float | None = None
    baseline_shuffle_read_bytes: int | None = None
    patched_shuffle_read_bytes: int | None = None
    baseline_cpu_efficiency_pct: float | None = None
    patched_cpu_efficiency_pct: float | None = None
    baseline_gc_overhead_pct: float | None = None
    patched_gc_overhead_pct: float | None = None
    baseline_cluster_utilization_pct: float | None = None
    patched_cluster_utilization_pct: float | None = None
    baseline_max_skew_ratio: float | None = None
    patched_max_skew_ratio: float | None = None
    baseline_stage_count: int = 0
    patched_stage_count: int = 0
    baseline_failure_count: int = 0
    patched_failure_count: int = 0


class WhatHappenedSummary(BaseModel):
    """Narrative and structured root-cause breakdown before vs after fix."""

    model_config = ConfigDict(extra="forbid")

    baseline_summary: str = ""
    patched_summary: str = ""
    root_causes: list[dict[str, Any]] = Field(default_factory=list)
    findings_before: list[dict[str, Any]] = Field(default_factory=list)
    findings_after: list[dict[str, Any]] = Field(default_factory=list)
    resolved_bottlenecks: list[str] = Field(default_factory=list)
    remaining_bottlenecks: list[str] = Field(default_factory=list)


class ConfigFixComparison(BaseModel):
    """Spark 3.5 configuration fix applied or proposed between runs."""

    model_config = ConfigDict(extra="forbid")

    patch_id: str | None = None
    shacl_validated: bool = False
    changes: list[ComparisonConfigItem] = Field(default_factory=list)
    spark_submit_flags: list[str] = Field(default_factory=list)


class CodeFixComparison(BaseModel):
    """PySpark/SQL code diff and rewrite guidance applied or proposed."""

    model_config = ConfigDict(extra="forbid")

    script_path: str | None = None
    has_code_changes: bool = False
    baseline_code: str = ""
    patched_code: str = ""
    unified_diff: str = ""
    code_rewrites: list[str] = Field(default_factory=list)
    tradeoffs: list[dict[str, Any]] = Field(default_factory=list)


class RunComparisonResponse(BaseModel):
    """Complete Before-vs-After comparison payload for a Spark job run."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    job_id: str
    job_title: str
    domain: str
    pair_status: Literal[
        "direct_pair",
        "custom_pair",
        "latest_job_pair",
        "baseline_only",
        "patched_only",
    ]
    fix_scope: Literal["config_and_code", "config_only"] = "config_and_code"
    baseline_run: RunSummaryItem | None = None
    patched_run: RunSummaryItem | None = None
    comparison: BeforeAfterComparison | None = None
    metrics: ComparisonMetrics
    what_happened: WhatHappenedSummary
    config_fix: ConfigFixComparison
    code_fix: CodeFixComparison
    stages_before: list[dict[str, Any]] = Field(default_factory=list)
    stages_after: list[dict[str, Any]] = Field(default_factory=list)
