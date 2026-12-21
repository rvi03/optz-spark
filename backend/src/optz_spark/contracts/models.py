"""Shared Pydantic v2 domain contracts for Optz-Spark."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class SeverityLevel(StrEnum):
    """Canonical severity ranking for diagnostic findings."""

    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INFO = "INFO"


class BottleneckFamily(StrEnum):
    """Canonical Apache Spark 3.5 bottleneck families."""

    BN_01 = "BN-01"
    BN_02 = "BN-02"
    BN_03 = "BN-03"
    BN_04 = "BN-04"
    BN_05 = "BN-05"
    BN_06 = "BN-06"
    BN_07 = "BN-07"
    BN_08 = "BN-08"
    BN_09 = "BN-09"
    BN_10 = "BN-10"


class ConfigScope(StrEnum):
    """Whether a Spark configuration requires session restart or is mutable."""

    STATIC = "STATIC"
    RUNTIME = "RUNTIME"


class ConfigStatus(StrEnum):
    """Lifecycle status of an Apache Spark 3.5 configuration property."""

    ACTIVE = "ACTIVE"
    NEW_3_5 = "NEW_3_5"
    INTERNAL = "INTERNAL"
    DEPRECATED = "DEPRECATED"


class ApplicationSummary(BaseModel):
    """High-level Spark application metadata parsed from event logs."""

    model_config = ConfigDict(extra="forbid")

    app_id: str
    app_name: str
    spark_version: str
    java_version: str = ""
    master_url: str = ""
    start_time_ms: int
    end_time_ms: int | None = None
    duration_ms: float = 0.0
    total_executor_cores: int = 0
    peak_executors: int = 0
    log_complete: bool = False


class EfficiencyMetrics(BaseModel):
    """Application-level critical-path and core-hour efficiency metrics."""

    model_config = ConfigDict(extra="forbid")

    total_core_ms: float = 0.0
    busy_core_ms: float = 0.0
    one_core_estimate_ms: float = 0.0
    cluster_utilization_pct: float = 0.0
    cpu_efficiency_pct: float = 0.0
    gc_overhead_pct: float = 0.0
    spill_waste_ratio: float = 0.0
    ideal_min_duration_ms: float = 0.0
    straggler_waste_ms: float = 0.0
    estimated_speedup_upper_bound: float = 1.0
    total_input_bytes: int = 0
    total_output_bytes: int = 0
    total_shuffle_read_bytes: int = 0
    total_shuffle_write_bytes: int = 0
    total_memory_spill_bytes: int = 0
    total_disk_spill_bytes: int = 0


class StageSummary(BaseModel):
    """Aggregated stage-level execution and skew summary."""

    model_config = ConfigDict(extra="forbid")

    stage_id: int
    stage_attempt_id: int = 0
    stage_name: str
    num_tasks: int
    duration_ms: float = 0.0
    status: str = "COMPLETED"
    p50_task_duration_ms: float = 0.0
    p95_task_duration_ms: float = 0.0
    max_task_duration_ms: float = 0.0
    duration_skew_ratio: float = 1.0
    input_bytes: int = 0
    shuffle_read_bytes: int = 0
    shuffle_write_bytes: int = 0
    disk_bytes_spilled: int = 0
    memory_bytes_spilled: int = 0
    jvm_gc_time_ms: float = 0.0


class DetectionFinding(BaseModel):
    """Single deterministic rule finding produced by the DuckDB engine."""

    model_config = ConfigDict(extra="forbid")

    rule_id: str
    bottleneck_id: BottleneckFamily
    severity: SeverityLevel
    title: str
    summary: str
    stage_id: int | None = None
    execution_id: int | None = None
    executor_id: str | None = None
    metrics: dict[str, float | int | str | bool] = Field(default_factory=dict)


class PlanHeuristicFinding(BaseModel):
    """Physical plan anti-pattern finding over SparkPlanInfo nodes."""

    model_config = ConfigDict(extra="forbid")

    heuristic_id: str
    bottleneck_id: BottleneckFamily
    severity: SeverityLevel
    execution_id: int
    node_id: int
    node_name: str
    node_summary: str


class ScrubAudit(BaseModel):
    """Redaction statistics proving zero secret or PII leakage."""

    model_config = ConfigDict(extra="forbid")

    total_redactions: int = 0
    redacted_config_keys: int = 0
    entity_counts: dict[str, int] = Field(default_factory=dict)


class TelemetryReport(BaseModel):
    """Canonical scrubbed Spark 3.5 telemetry report over Parquet/DuckDB."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = "1.0.0"
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    job_id: str | None = None
    run_variant: str = "baseline"
    parquet_prefix: str
    application: ApplicationSummary
    efficiency: EfficiencyMetrics
    findings: list[DetectionFinding] = Field(default_factory=list)
    plan_heuristics: list[PlanHeuristicFinding] = Field(default_factory=list)
    top_stages: list[StageSummary] = Field(default_factory=list)
    spark_configs: dict[str, str] = Field(default_factory=dict)
    failure_count: int = 0
    scrub_audit: ScrubAudit = Field(default_factory=ScrubAudit)


class CitationSpan(BaseModel):
    """Verifiable citation pointing to apache/spark branch-3.5 docs."""

    model_config = ConfigDict(extra="forbid")

    doc_file: str
    section_anchor: str
    section_breadcrumb: str
    spark_version: str = "3.5"
    config_keys: list[str] = Field(default_factory=list)
    snippet: str
    score: float = 0.0


class ConfigChange(BaseModel):
    """Single recommended Spark 3.5 configuration property change."""

    model_config = ConfigDict(extra="forbid")

    config_key: str
    current_value: str | None = None
    recommended_value: str
    scope: ConfigScope
    rationale: str
    doc_anchor: str | None = None


class TradeoffNotice(BaseModel):
    """Resource or correctness tradeoff associated with a tuning patch."""

    model_config = ConfigDict(extra="forbid")

    risk_level: str
    impacted_resource: str
    mitigation_note: str


class PatchDiff(BaseModel):
    """Validated configuration and code optimization patch."""

    model_config = ConfigDict(extra="forbid")

    patch_id: str
    app_id: str
    spark_version: str = "3.5"
    config_changes: list[ConfigChange] = Field(default_factory=list)
    code_rewrites: list[str] = Field(default_factory=list)
    tradeoffs: list[TradeoffNotice] = Field(default_factory=list)
    spark_submit_flags: list[str] = Field(default_factory=list)
    estimated_speedup_min: float = 1.0
    estimated_speedup_max: float = 1.0
    shacl_validated: bool = False


class ConfigViolation(BaseModel):
    """Dependency, conflict, or deprecation violation detected on configs."""

    model_config = ConfigDict(extra="forbid")

    rule_id: str
    violation_type: str
    severity: str
    config_keys: list[str]
    message: str
    resolution: str


class RootCauseDiagnosis(BaseModel):
    """Single grounded root-cause explanation linked to telemetry and docs."""

    model_config = ConfigDict(extra="forbid")

    bottleneck_id: BottleneckFamily
    rule_ids: list[str]
    severity: SeverityLevel
    title: str
    explanation: str
    evidence_metrics: dict[str, float | int | str | bool] = Field(
        default_factory=dict
    )
    citations: list[CitationSpan] = Field(default_factory=list)


class DiagnosisReport(BaseModel):
    """Verified multi-agent diagnosis report with grounded patch diff."""

    model_config = ConfigDict(extra="forbid")

    diagnosis_id: str
    app_id: str
    spark_version: str = "3.5"
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    verified: bool = False
    summary: str
    root_causes: list[RootCauseDiagnosis] = Field(default_factory=list)
    patch: PatchDiff | None = None
    config_violations: list[ConfigViolation] = Field(default_factory=list)
    citations: list[CitationSpan] = Field(default_factory=list)


class AgentTraceEvent(BaseModel):
    """Structured trace event emitted during multi-agent execution."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    step_index: int
    agent_name: str
    event_type: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    tool_name: str | None = None
    summary: str
    latency_ms: float = 0.0
    token_count: int = 0
    cost_usd: float = 0.0


class EvalLayerScore(BaseModel):
    """Evaluation score for one domain of the 8-domain quality gate."""

    model_config = ConfigDict(extra="forbid")

    layer_id: str
    layer_name: str
    domain_group: str = ""
    grader_modality: str = "code"
    passed: bool
    metrics: dict[str, float] = Field(default_factory=dict)
    threshold_notes: str = ""


class EvalScorecard(BaseModel):
    """Aggregated 8-domain Pydantic Evals evaluation scorecard."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    spark_version: str = "3.5"
    framework: str = "pydantic-evals"
    grader_cascade: dict[str, int] = Field(default_factory=dict)
    overall_passed: bool
    total_cost_usd: float = 0.0
    layers: list[EvalLayerScore] = Field(default_factory=list)
