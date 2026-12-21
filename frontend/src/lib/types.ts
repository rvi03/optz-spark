/**
 * Shared TypeScript contracts mirroring the Optz-Spark FastAPI + Pydantic v2 API.
 */

export type SeverityLevel = 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW' | 'INFO';

export type ConfigScope = 'STATIC' | 'RUNTIME';

export type RunStatus =
  | 'QUEUED'
  | 'SPARK_RUNNING'
  | 'LOGS_PARSED'
  | 'AGENTS_DIAGNOSING'
  | 'READY'
  | 'FAILED';

export type RunVariant = 'baseline' | 'patched';

export type AskScope = 'current_run' | 'current_job' | 'all_history';

export type GuardrailStatus = 'passed' | 'sanitized' | 'blocked';

export interface GuardrailReport {
  status: GuardrailStatus;
  input_checks: string[];
  output_checks: string[];
  blocked_reason: string | null;
  warnings: string[];
  pii_redacted: boolean;
  unverified_configs_detected: string[];
  latency_ms: number;
}

export interface LoginRequest {
  username: string;
  password: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  username: string;
  tenant_id: string;
  auth_mode: string;
}

export interface LogoutResponse {
  revoked: boolean;
  message: string;
}

export interface StreamTicketResponse {
  ticket: string;
  expires_in: number;
  events_url: string;
}

export interface UserPrincipal {
  sub: string;
  username: string;
  tenant_id: string;
  auth_mode: string;
}

export interface JobCatalogItem {
  job_id: string;
  title: string;
  domain: string;
  expected_rules: string[];
  expected_bottlenecks: string[];
  doc_anchors: string[];
  baseline_configs: Record<string, string>;
  patched_configs: Record<string, string>;
  resource_configs?: Record<string, string>;
}

export interface TriggerRunRequest {
  job_id: string;
  variant: RunVariant;
}

export interface TriggerRunResponse {
  run_id: string;
  job_id: string;
  variant: string;
  parent_run_id: string | null;
  status: string;
  events_url: string;
}

export interface BeforeAfterComparison {
  baseline_run_id: string;
  patched_run_id: string;
  baseline_duration_ms: number;
  patched_duration_ms: number;
  speedup_ratio: number;
  time_saved_ms: number;
  time_saved_pct: number;
  baseline_disk_spill_bytes: number;
  patched_disk_spill_bytes: number;
  spill_reduction_pct: number;
}

export interface RunSummaryItem {
  run_id: string;
  job_id: string;
  variant: string;
  parent_run_id: string | null;
  status: RunStatus | string;
  stage_message: string;
  app_id: string | null;
  duration_ms: number;
  disk_spill_bytes: number;
  shuffle_write_bytes?: number;
  cpu_efficiency_pct?: number | null;
  gc_overhead_pct?: number | null;
  executor_cores?: number;
  finding_count?: number;
  top_bottleneck?: string | null;
  speedup_ratio?: number | null;
  time_saved_ms?: number;
  verified: boolean;
  cost_usd: number;
  total_tokens: number;
  created_at: string;
  completed_at: string | null;
}

export interface RunsDashboardResponse {
  total_runs: number;
  ready_runs: number;
  verified_rate_pct: number;
  avg_speedup_ratio: number;
  total_cost_usd: number;
  total_time_saved_ms?: number;
  total_core_hours_saved?: number;
  estimated_compute_cost_saved_usd?: number;
  total_spill_saved_bytes?: number;
  optimized_jobs_count?: number;
  active_bottleneck_counts?: Record<string, number>;
  runs: RunSummaryItem[];
}

export interface ApplicationSummary {
  app_id: string;
  app_name: string;
  spark_version: string;
  java_version: string;
  master_url: string;
  start_time_ms: number;
  end_time_ms: number | null;
  duration_ms: number;
  total_executor_cores: number;
  peak_executors: number;
  log_complete: boolean;
}

export interface EfficiencyMetrics {
  total_core_ms: number;
  busy_core_ms: number;
  one_core_estimate_ms: number;
  cluster_utilization_pct: number;
  cpu_efficiency_pct: number;
  gc_overhead_pct: number;
  spill_waste_ratio: number;
  ideal_min_duration_ms: number;
  straggler_waste_ms: number;
  estimated_speedup_upper_bound: number;
  total_input_bytes: number;
  total_output_bytes: number;
  total_shuffle_read_bytes: number;
  total_shuffle_write_bytes: number;
  total_memory_spill_bytes: number;
  total_disk_spill_bytes: number;
}

export interface StageSummary {
  stage_id: number;
  stage_attempt_id: number;
  stage_name: string;
  num_tasks: number;
  duration_ms: number;
  status: string;
  p50_task_duration_ms: number;
  p95_task_duration_ms: number;
  max_task_duration_ms: number;
  duration_skew_ratio: number;
  input_bytes: number;
  shuffle_read_bytes: number;
  shuffle_write_bytes: number;
  disk_bytes_spilled: number;
  memory_bytes_spilled: number;
  jvm_gc_time_ms: number;
}

export interface DetectionFinding {
  rule_id: string;
  bottleneck_id: string;
  severity: SeverityLevel;
  title: string;
  summary: string;
  stage_id: number | null;
  execution_id: number | null;
  executor_id: string | null;
  metrics: Record<string, number | string | boolean>;
}

export interface PlanHeuristicFinding {
  heuristic_id: string;
  bottleneck_id: string;
  severity: SeverityLevel;
  execution_id: number;
  node_id: number;
  node_name: string;
  node_summary: string;
}

export interface ScrubAudit {
  total_redactions: number;
  redacted_config_keys: number;
  entity_counts: Record<string, number>;
}

export interface TelemetryReport {
  schema_version: string;
  generated_at: string;
  job_id: string | null;
  run_variant: string;
  parquet_prefix: string;
  application: ApplicationSummary;
  efficiency: EfficiencyMetrics;
  findings: DetectionFinding[];
  plan_heuristics: PlanHeuristicFinding[];
  top_stages: StageSummary[];
  spark_configs: Record<string, string>;
  failure_count: number;
  scrub_audit: ScrubAudit;
}

export interface CitationSpan {
  doc_file: string;
  section_anchor: string;
  section_breadcrumb: string;
  spark_version: string;
  config_keys: string[];
  snippet: string;
  score: number;
}

export interface ConfigChange {
  config_key: string;
  current_value: string | null;
  recommended_value: string;
  scope: ConfigScope;
  rationale: string;
  doc_anchor: string | null;
}

export interface TradeoffNotice {
  risk_level: string;
  impacted_resource: string;
  mitigation_note: string;
}

export interface PatchDiff {
  patch_id: string;
  app_id: string;
  spark_version: string;
  config_changes: ConfigChange[];
  code_rewrites: string[];
  tradeoffs: TradeoffNotice[];
  spark_submit_flags: string[];
  estimated_speedup_min: number;
  estimated_speedup_max: number;
  shacl_validated: boolean;
}

export interface ConfigViolation {
  rule_id: string;
  violation_type: string;
  severity: string;
  config_keys: string[];
  message: string;
  resolution: string;
}

export interface RootCauseDiagnosis {
  bottleneck_id: string;
  rule_ids: string[];
  severity: SeverityLevel;
  title: string;
  explanation: string;
  evidence_metrics: Record<string, number | string | boolean>;
  citations: CitationSpan[];
}

export interface DiagnosisReport {
  diagnosis_id: string;
  app_id: string;
  spark_version: string;
  created_at: string;
  verified: boolean;
  summary: string;
  root_causes: RootCauseDiagnosis[];
  patch: PatchDiff | null;
  config_violations: ConfigViolation[];
  citations: CitationSpan[];
}

export interface AgentTraceEvent {
  run_id: string;
  step_index: number;
  agent_name: string;
  event_type: string;
  timestamp: string;
  tool_name: string | null;
  summary: string;
  latency_ms: number;
  token_count: number;
  cost_usd: number;
}

export interface RunDetailResponse {
  run: RunSummaryItem;
  telemetry_report: TelemetryReport | null;
  diagnosis_report: DiagnosisReport | null;
  trace_events: AgentTraceEvent[];
  comparison: BeforeAfterComparison | null;
  error_message: string | null;
}

export interface RunSseEnvelope {
  run_id: string;
  event: 'stage' | 'agent_step' | 'complete' | 'error' | string;
  timestamp: string;
  data: Record<string, unknown>;
}

export interface AskAIConversationTurn {
  question: string;
  answer: string;
}

export interface AskAIRequest {
  question: string;
  scope: AskScope;
  run_id?: string | null;
  job_id?: string | null;
  history?: AskAIConversationTurn[];
}

export interface AskAIHistoryItem {
  message_id: string;
  scope: AskScope | string;
  run_id: string | null;
  job_id: string | null;
  question: string;
  response: AskAIResponse;
  created_at: string;
}

export interface AskAIHistoryResponse {
  scope: string | null;
  run_id: string | null;
  job_id: string | null;
  items: AskAIHistoryItem[];
}

export interface AskAIClearHistoryRequest {
  scope?: AskScope | null;
  run_id?: string | null;
  job_id?: string | null;
}

export interface AskAIClearHistoryResponse {
  cleared: number;
}

export interface AskAIResponse {
  answer: string;
  scope: AskScope;
  run_id: string | null;
  job_id?: string | null;
  rewritten_query?: string | null;
  query_intent?: string;
  rewrite_strategy?: string;
  guardrail?: GuardrailReport;
  citations: CitationSpan[];
  suggested_configs: ConfigChange[];
  memory_facts_used: number;
  blocked_injections: string[];
  cost_usd: number;
  tokens_used: number;
  cached: boolean;
  llm_mode?: string;
}

export interface ArchitectureStage {
  id: string;
  name: string;
  engine: string;
  mcp_server?: string;
  models?: {
    fast: string;
    reasoning: string;
  };
}

export interface ArchitectureOverviewResponse {
  read_only: boolean;
  spark_version: string;
  eval_framework?: string;
  stages: ArchitectureStage[];
}

export interface SqlExecutionRow {
  execution_id: number;
  description: string | null;
  duration_ms: number | null;
  aqe_update_count: number | null;
  error_message: string | null;
}

export interface SqlPlanNodeRow {
  execution_id: number;
  plan_phase: string;
  node_id: number;
  parent_node_id: number | null;
  depth: number;
  node_name: string;
  simple_string: string;
}

export interface StageTimelineRow {
  stage_id: number;
  stage_attempt_id: number;
  stage_name: string;
  num_tasks: number;
  submission_time_ms: number | null;
  completion_time_ms: number | null;
  duration_ms: number | null;
  status: string;
}

export interface TaskQuantileRow {
  stage_id: number;
  min_ms: number;
  p25_ms: number;
  p50_ms: number;
  p75_ms: number;
  p95_ms: number;
  max_ms: number;
}

export interface StageSkewRow {
  stage_id: number;
  stage_name: string | null;
  completed_tasks: number;
  p50_duration_ms: number;
  p95_duration_ms: number;
  max_duration_ms: number;
  duration_skew_ratio: number | null;
  shuffle_read_skew_ratio: number | null;
  max_shuffle_read_bytes: number;
  total_disk_spill_bytes: number;
}

export interface DuckDBColumnSpec {
  name: string;
  data_type: string;
  category: string;
  note: string;
}

export interface DuckDBForeignKeyRef {
  column: string;
  target_table: string;
}

export interface DuckDBCatalogTable {
  table_name: string;
  label: string;
  layer: 'context' | 'execution' | 'sql' | 'health' | string;
  description: string;
  primary_key: string;
  foreign_keys: DuckDBForeignKeyRef[];
  total_columns: number;
  row_count: number;
  major_columns: DuckDBColumnSpec[];
  sample_rows: Record<string, string | number | boolean | null>[];
  sample_source: 'duckdb' | 'report_fallback' | string;
}

export interface EnrichedDetectionFinding extends DetectionFinding {
  source_tables?: string[];
}

export interface ExecutorWorkerMetricsRow {
  executor_id: string;
  host: string;
  total_cores: number;
  active_duration_ms: number;
  is_oom_or_lost: boolean;
  total_tasks: number;
  run_time_ms: number;
  cpu_time_ms: number;
  gc_time_ms: number;
  cpu_efficiency_pct: number | null;
  busy_utilization_pct?: number | null;
  consumed_cores?: number | null;
  gc_overhead_pct: number | null;
  peak_execution_memory_bytes: number;
  memory_spilled_bytes: number;
  disk_spilled_bytes: number;
  shuffle_read_bytes: number;
  shuffle_write_bytes: number;
}

export interface TelemetryPipelineStep {
  step: string;
  name: string;
  detail: string;
}

export interface TelemetrySchemaTable {
  table_name: string;
  label: string;
  layer: 'context' | 'execution' | 'sql' | 'health' | string;
  description: string;
  primary_key: string;
  foreign_keys: DuckDBForeignKeyRef[];
  total_columns: number;
  major_columns: DuckDBColumnSpec[];
  used_by_rules: string[];
}

export interface TelemetrySqlRuleSpec {
  rule_id: string;
  group_id: string;
  group_label: string;
  bottleneck_id: string;
  title: string;
  signal: string;
  key_columns: string[];
  source_tables: string[];
}

export interface ArchitectureTelemetrySchemaResponse {
  read_only: boolean;
  spark_version: string;
  table_count: number;
  total_columns: number;
  rule_count: number;
  mcp_server: string;
  pipeline_steps: TelemetryPipelineStep[];
  tables: TelemetrySchemaTable[];
  rules: TelemetrySqlRuleSpec[];
}

export interface ArchitectureDuckDBResponse {
  read_only: boolean;
  run_id: string;
  app_id: string;
  job_id?: string;
  variant?: string;
  parquet_prefix?: string;
  application?: ApplicationSummary;
  efficiency: EfficiencyMetrics;
  scrub_audit?: ScrubAudit;
  failure_count?: number;
  findings?: EnrichedDetectionFinding[];
  catalog_tables?: DuckDBCatalogTable[];
  top_stages: StageSummary[];
  sql_plans: {
    executions: SqlExecutionRow[];
    plan_nodes: SqlPlanNodeRow[];
  };
  timeline: {
    stages: StageTimelineRow[];
    task_duration_quantiles: TaskQuantileRow[];
  };
  skew: {
    stages: StageSkewRow[];
  };
  executors?: {
    workers: ExecutorWorkerMetricsRow[];
  };
}

export interface OntologyRootCauseNode {
  id: string;
  label: string;
  kind: string;
  family: string;
}

export interface OntologyConflictEdge {
  id: string;
  source: string;
  target: string;
  relation: string;
  conflict_type: string;
  invariant: string;
  resolution?: string;
}

export interface OntologyDependencyEdge {
  id: string;
  source: string;
  target: string;
  relation: string;
  condition: string;
  violation_effect?: string;
}

export type OntologyNodeType =
  'Symptom' | 'RootCause' | 'Action' | 'SparkConfig' | 'Tradeoff';

export interface OntologyGraphNode {
  id: string;
  label: string;
  full_name: string;
  node_type: OntologyNodeType;
  description: string;
  properties: Record<string, string>;
}

export interface OntologyGraphEdge {
  id: string;
  source: string;
  target: string;
  relation: string;
}

export interface ArchitectureOntologyResponse {
  source: string;
  spark_version: string;
  read_only: boolean;
  stats: Record<string, number>;
  root_causes: OntologyRootCauseNode[];
  conflicts: OntologyConflictEdge[];
  dependencies: OntologyDependencyEdge[];
  graph_nodes?: OntologyGraphNode[];
  graph_edges?: OntologyGraphEdge[];
}

export interface MemoryFactItem {
  fact: string;
  valid_at?: string | null;
  invalid_at?: string | null;
  created_at?: string | null;
  uuid?: string;
}

export interface ProceduralPlaybookItem {
  playbook_id?: string;
  job_id: string;
  bottleneck_id: string;
  rule_ids?: string[];
  verified_speedup_ratio?: number | null;
  created_at?: string;
  patch?: PatchDiff;
}

export interface ArchitectureMemoryResponse {
  read_only: boolean;
  tenant_id: string;
  query: string;
  source: string;
  facts: MemoryFactItem[];
  playbooks: ProceduralPlaybookItem[];
}

export interface ArchitectureRagResponse {
  read_only: boolean;
  spark_version: string;
  query: string;
  fusion: string;
  citations: CitationSpan[];
}

export interface SwarmTopologyNode {
  id: string;
  label: string;
  model_tier?: string;
  mcp_server?: string;
  next: string[];
}

export interface ArchitectureSwarmResponse {
  read_only: boolean;
  run_id: string;
  status: string;
  verified: boolean;
  critic_retries: number;
  cost_usd: number;
  total_tokens: number;
  eval_framework?: string;
  topology: SwarmTopologyNode[];
  trace_events: AgentTraceEvent[];
}

export interface EvalLayerScore {
  layer_id: string;
  layer_name: string;
  domain_group?: string;
  grader_modality?: string;
  passed: boolean;
  metrics: Record<string, number>;
  threshold_notes: string;
}

export interface EvalScorecard {
  run_id: string;
  created_at: string;
  spark_version: string;
  framework?: string;
  grader_cascade?: Record<string, number>;
  overall_passed: boolean;
  total_cost_usd: number;
  layers: EvalLayerScore[];
}

export interface EvalsLatestResponse {
  read_only: boolean;
  eval_framework?: string;
  scorecard: EvalScorecard | null;
}

export interface GoldenIncidentCase {
  case_id: string;
  category: string;
  job_id: string;
  spark_version: string;
  expected_detection_rules: string[];
  expected_bottlenecks: string[];
  expected_severity_order?: string[];
  required_config_keys: string[];
  forbidden_config_keys: string[];
  expected_doc_anchors: string[];
  expected_mcp_tools?: string[];
  pii_canaries_must_not_appear?: string[];
  min_speedup_ratio_after_patch: number;
}

export interface EvalsGoldenResponse {
  read_only: boolean;
  spark_version: string;
  case_count: number;
  cases: GoldenIncidentCase[];
}

export interface ServiceHealthItem {
  name: string;
  healthy: boolean;
  detail: string;
}

export interface PlatformHealthResponse {
  status: string;
  spark_version: string;
  llm_mode: string;
  services: ServiceHealthItem[];
}

export interface ClusterWorkerNode {
  id: string;
  host: string;
  cores: number;
  cores_used: number;
  memory_mb: number;
  memory_used_mb: number;
  state: string;
}

export interface ClusterInfoResponse {
  status: string;
  master_url: string;
  spark_version: string;
  total_workers: number;
  alive_workers: number;
  total_cores: number;
  used_cores: number;
  total_memory_mb: number;
  used_memory_mb: number;
  driver_memory: string;
  executor_memory: string;
  executor_cores: number;
  executor_instances: number;
  workers: ClusterWorkerNode[];
}

export interface RunStagesPageCounts {
  all: number;
  bottlenecks: number;
  spill: number;
  skew: number;
  failed: number;
}

export interface RunStagesPageResponse {
  app_id: string;
  page: number;
  page_size: number;
  total: number;
  counts: RunStagesPageCounts;
  stages: StageSummary[];
}

export interface ComparisonConfigItem {
  config_key: string;
  before_value: string | null;
  after_value: string;
  scope: string;
  rationale: string;
  doc_anchor: string | null;
  source: 'ai_patch' | 'applied_runtime' | 'catalog_preset';
}

export interface ComparisonMetrics {
  baseline_duration_ms: number | null;
  patched_duration_ms: number | null;
  speedup_ratio: number | null;
  time_saved_ms: number | null;
  time_saved_pct: number | null;
  baseline_disk_spill_bytes: number | null;
  patched_disk_spill_bytes: number | null;
  spill_reduction_pct: number | null;
  baseline_memory_spill_bytes: number | null;
  patched_memory_spill_bytes: number | null;
  baseline_shuffle_write_bytes: number | null;
  patched_shuffle_write_bytes: number | null;
  shuffle_reduction_pct: number | null;
  baseline_shuffle_read_bytes: number | null;
  patched_shuffle_read_bytes: number | null;
  baseline_cpu_efficiency_pct: number | null;
  patched_cpu_efficiency_pct: number | null;
  baseline_gc_overhead_pct: number | null;
  patched_gc_overhead_pct: number | null;
  baseline_cluster_utilization_pct: number | null;
  patched_cluster_utilization_pct: number | null;
  baseline_max_skew_ratio: number | null;
  patched_max_skew_ratio: number | null;
  baseline_stage_count: number;
  patched_stage_count: number;
  baseline_failure_count: number;
  patched_failure_count: number;
}

export interface WhatHappenedSummary {
  baseline_summary: string;
  patched_summary: string;
  root_causes: RootCauseDiagnosis[];
  findings_before: DetectionFinding[];
  findings_after: DetectionFinding[];
  resolved_bottlenecks: string[];
  remaining_bottlenecks: string[];
}

export interface ConfigFixComparison {
  patch_id: string | null;
  shacl_validated: boolean;
  changes: ComparisonConfigItem[];
  spark_submit_flags: string[];
}

export interface CodeFixComparison {
  script_path: string | null;
  has_code_changes: boolean;
  baseline_code: string;
  patched_code: string;
  unified_diff: string;
  code_rewrites: string[];
  tradeoffs: TradeoffNotice[];
}

export interface RunComparisonResponse {
  run_id: string;
  job_id: string;
  job_title: string;
  domain: string;
  pair_status:
    | 'direct_pair'
    | 'custom_pair'
    | 'latest_job_pair'
    | 'baseline_only'
    | 'patched_only';
  fix_scope: 'config_and_code' | 'config_only';
  baseline_run: RunSummaryItem | null;
  patched_run: RunSummaryItem | null;
  comparison: BeforeAfterComparison | null;
  metrics: ComparisonMetrics;
  what_happened: WhatHappenedSummary;
  config_fix: ConfigFixComparison;
  code_fix: CodeFixComparison;
  stages_before: StageSummary[];
  stages_after: StageSummary[];
}
