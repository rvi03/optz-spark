/**
 * Typed HTTP + SSE client for the Optz-Spark FastAPI backend.
 */

import type {
  ArchitectureDuckDBResponse,
  ArchitectureMemoryResponse,
  ArchitectureOntologyResponse,
  ArchitectureOverviewResponse,
  ArchitectureRagResponse,
  ArchitectureSwarmResponse,
  ArchitectureTelemetrySchemaResponse,
  AskAIClearHistoryRequest,
  AskAIClearHistoryResponse,
  AskAIHistoryResponse,
  AskAIRequest,
  AskAIResponse,
  AskScope,
  ClusterInfoResponse,
  EvalsGoldenResponse,
  EvalsLatestResponse,
  JobCatalogItem,
  LoginRequest,
  LoginResponse,
  LogoutResponse,
  PlatformHealthResponse,
  RunComparisonResponse,
  RunDetailResponse,
  RunStagesPageResponse,
  RunsDashboardResponse,
  StreamTicketResponse,
  TriggerRunRequest,
  TriggerRunResponse,
  UserPrincipal,
} from './types';

/**
 * Base URL for the Optz-Spark FastAPI service.
 */
export const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_BASE_URL ?? ''
).replace(/\/+$/, '');

/**
 * Structured error returned when an API request fails.
 */
export class ApiError extends Error {
  public readonly status: number;

  public constructor(status: number, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

async function apiFetch<T>(
  path: string,
  options: {
    method?: 'GET' | 'POST';
    token?: string | null;
    body?: unknown;
  } = {}
): Promise<T> {
  const headers: Record<string, string> = {
    Accept: 'application/json',
  };
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  if (options.token) {
    headers.Authorization = `Bearer ${options.token}`;
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: options.method ?? 'GET',
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  });

  if (!response.ok) {
    let detail = `Request failed with status ${response.status}`;
    try {
      const errBody = (await response.json()) as { detail?: string };
      if (typeof errBody.detail === 'string' && errBody.detail.length > 0) {
        detail = errBody.detail;
      }
    } catch {
      // Preserve fallback HTTP status message when response body is non-JSON.
    }
    throw new ApiError(response.status, detail);
  }

  return (await response.json()) as T;
}

/**
 * Authenticate with username and password (local JWT mode, no MFA).
 */
export function loginWithCredentials(
  payload: LoginRequest
): Promise<LoginResponse> {
  return apiFetch<LoginResponse>('/api/v1/auth/login', {
    method: 'POST',
    body: payload,
  });
}

/**
 * Revoke the active session JWT server-side via the JTI blocklist.
 */
export function logoutSession(token: string): Promise<LogoutResponse> {
  return apiFetch<LogoutResponse>('/api/v1/auth/logout', {
    method: 'POST',
    token,
  });
}

/**
 * Fetch the authenticated user principal and tenant claim.
 */
export function fetchCurrentUser(token: string): Promise<UserPrincipal> {
  return apiFetch<UserPrincipal>('/api/v1/auth/me', { token });
}

/**
 * Fetch the curated runnable Apache Spark 3.5 job catalog.
 */
export function fetchJobsCatalog(token: string): Promise<JobCatalogItem[]> {
  return apiFetch<JobCatalogItem[]>('/api/v1/jobs', { token });
}

/**
 * Fetch KPI aggregates and tenant-scoped recent Spark 3.5 runs.
 */
export function fetchRunsDashboard(
  token: string,
  limit = 25,
  options?: { jobId?: string; offset?: number }
): Promise<RunsDashboardResponse> {
  const params = new URLSearchParams({ limit: String(limit) });
  if (options?.jobId) {
    params.set('job_id', options.jobId);
  }
  if (options?.offset && options.offset > 0) {
    params.set('offset', String(options.offset));
  }
  return apiFetch<RunsDashboardResponse>(`/api/v1/runs?${params.toString()}`, {
    token,
  });
}

/**
 * Trigger a one-click Run & Diagnose execution on a curated Spark 3.5 workload.
 */
export function triggerSparkRun(
  token: string,
  payload: TriggerRunRequest
): Promise<TriggerRunResponse> {
  return apiFetch<TriggerRunResponse>('/api/v1/runs', {
    method: 'POST',
    token,
    body: payload,
  });
}

/**
 * Fetch the complete Run Diagnosis payload (telemetry, diagnosis, trace, comparison).
 */
export function fetchRunDetail(
  token: string,
  runId: string
): Promise<RunDetailResponse> {
  return apiFetch<RunDetailResponse>(
    `/api/v1/runs/${encodeURIComponent(runId)}`,
    { token }
  );
}

/**
 * Fetch the complete Before-vs-After Run Comparison payload (metrics, configs, code diff).
 */
export function fetchRunComparison(
  token: string,
  runId: string,
  compareWith?: string | null
): Promise<RunComparisonResponse> {
  const qs =
    compareWith && compareWith !== runId
      ? `?compare_with=${encodeURIComponent(compareWith)}`
      : '';
  return apiFetch<RunComparisonResponse>(
    `/api/v1/runs/${encodeURIComponent(runId)}/comparison${qs}`,
    { token }
  );
}

/**
 * Trigger Apply Patch & Re-Run linked to an existing baseline run.
 */
export function triggerApplyPatchAndRerun(
  token: string,
  runId: string
): Promise<TriggerRunResponse> {
  return apiFetch<TriggerRunResponse>(
    `/api/v1/runs/${encodeURIComponent(runId)}/apply-patch`,
    {
      method: 'POST',
      token,
    }
  );
}

/**
 * Request a short-lived single-use SSE stream ticket for a Spark run.
 */
export function createRunStreamTicket(
  token: string,
  runId: string
): Promise<StreamTicketResponse> {
  return apiFetch<StreamTicketResponse>(
    `/api/v1/runs/${encodeURIComponent(runId)}/stream-ticket`,
    {
      method: 'POST',
      token,
    }
  );
}

/**
 * Build an EventSource URL authenticated with a short-lived single-use ticket.
 */
export function buildRunEventsUrlWithTicket(
  runId: string,
  ticket: string
): string {
  const params = new URLSearchParams({ ticket });
  return `${API_BASE_URL}/api/v1/runs/${encodeURIComponent(runId)}/events?${params.toString()}`;
}

/**
 * Query the grounded Global Ask AI assistant.
 */
export function postAskAI(
  token: string,
  payload: AskAIRequest
): Promise<AskAIResponse> {
  return apiFetch<AskAIResponse>('/api/v1/ask-ai', {
    method: 'POST',
    token,
    body: payload,
  });
}

/**
 * Fetch persisted Ask AI conversation turns for the given scope.
 */
export function fetchAskAIHistory(
  token: string,
  params: {
    scope: AskScope;
    runId?: string | null;
    jobId?: string | null;
    limit?: number;
  }
): Promise<AskAIHistoryResponse> {
  const qs = new URLSearchParams({
    scope: params.scope,
    limit: String(params.limit ?? 50),
  });
  if (params.scope === 'current_run' && params.runId) {
    qs.set('run_id', params.runId);
  }
  if (
    (params.scope === 'current_job' || params.scope === 'current_run') &&
    params.jobId
  ) {
    qs.set('job_id', params.jobId);
  }
  return apiFetch<AskAIHistoryResponse>(
    `/api/v1/ask-ai/history?${qs.toString()}`,
    { token }
  );
}

/**
 * Clear persisted Ask AI conversation turns for the given scope.
 */
export function clearAskAIHistory(
  token: string,
  payload: AskAIClearHistoryRequest
): Promise<AskAIClearHistoryResponse> {
  return apiFetch<AskAIClearHistoryResponse>('/api/v1/ask-ai/history/clear', {
    method: 'POST',
    token,
    body: payload,
  });
}

/**
 * Fetch the strictly read-only 5-stage Architecture Explorer overview.
 */
export function fetchArchitectureOverview(
  token: string
): Promise<ArchitectureOverviewResponse> {
  return apiFetch<ArchitectureOverviewResponse>(
    '/api/v1/architecture/overview',
    { token }
  );
}

/**
 * Fetch strictly component-level DuckDB schema, columns, and 14 SQL rule specs.
 */
export function fetchArchitectureTelemetrySchema(
  token: string
): Promise<ArchitectureTelemetrySchemaResponse> {
  return apiFetch<ArchitectureTelemetrySchemaResponse>(
    '/api/v1/architecture/telemetry-schema',
    { token }
  );
}

/**
 * Fetch read-only DuckDB telemetry, SQL DAG, and quantile metrics for a run.
 */
export function fetchArchitectureDuckDB(
  token: string,
  runId: string
): Promise<ArchitectureDuckDBResponse> {
  return apiFetch<ArchitectureDuckDBResponse>(
    `/api/v1/architecture/duckdb/${encodeURIComponent(runId)}`,
    { token }
  );
}

/**
 * Fetch read-only Spark 3.5 LinkML/PySHACL/Neo4j ontology snapshot.
 */
export function fetchArchitectureOntology(
  token: string
): Promise<ArchitectureOntologyResponse> {
  return apiFetch<ArchitectureOntologyResponse>(
    '/api/v1/architecture/ontology',
    { token }
  );
}

/**
 * Fetch read-only tenant-isolated Graphiti bi-temporal memory facts & playbooks.
 */
export function fetchArchitectureMemory(
  token: string,
  query = 'baseline patched'
): Promise<ArchitectureMemoryResponse> {
  const params = new URLSearchParams({ q: query });
  return apiFetch<ArchitectureMemoryResponse>(
    `/api/v1/architecture/memory?${params.toString()}`,
    { token }
  );
}

/**
 * Fetch read-only Qdrant hybrid RAG search results over Spark 3.5 docs.
 */
export function fetchArchitectureRag(
  token: string,
  query: string,
  topK = 5
): Promise<ArchitectureRagResponse> {
  const params = new URLSearchParams({ q: query, top_k: String(topK) });
  return apiFetch<ArchitectureRagResponse>(
    `/api/v1/architecture/rag?${params.toString()}`,
    { token }
  );
}

/**
 * Fetch read-only LangGraph swarm topology and execution trace for a run.
 */
export function fetchArchitectureSwarm(
  token: string,
  runId: string
): Promise<ArchitectureSwarmResponse> {
  return apiFetch<ArchitectureSwarmResponse>(
    `/api/v1/architecture/swarm/${encodeURIComponent(runId)}`,
    { token }
  );
}

/**
 * Fetch the latest read-only 8-domain Pydantic Evals EvalScorecard.
 */
export function fetchEvalsLatest(token: string): Promise<EvalsLatestResponse> {
  return apiFetch<EvalsLatestResponse>('/api/v1/evals/latest', { token });
}

/**
 * Fetch the read-only Golden Spark 3.5 incident benchmark cases.
 */
export function fetchEvalsGolden(token: string): Promise<EvalsGoldenResponse> {
  return apiFetch<EvalsGoldenResponse>('/api/v1/evals/golden', { token });
}

/**
 * Fetch live platform service health across Spark and backing stores.
 */
export function fetchPlatformHealth(): Promise<PlatformHealthResponse> {
  return apiFetch<PlatformHealthResponse>('/health');
}

/**
 * Fetch live Spark Standalone cluster configuration and worker capacity.
 */
export function fetchClusterInfo(token: string): Promise<ClusterInfoResponse> {
  return apiFetch<ClusterInfoResponse>('/api/v1/cluster', { token });
}

/**
 * Fetch a server-paginated, filtered, and sorted page of Spark stages for a run.
 */
export function fetchRunStagesPage(
  token: string,
  runId: string,
  params: {
    page: number;
    pageSize: number;
    filter: string;
    q: string;
    sort: string;
  }
): Promise<RunStagesPageResponse> {
  const qs = new URLSearchParams({
    page: String(params.page),
    page_size: String(params.pageSize),
    filter: params.filter,
    q: params.q,
    sort: params.sort,
  });
  return apiFetch<RunStagesPageResponse>(
    `/api/v1/runs/${encodeURIComponent(runId)}/stages?${qs.toString()}`,
    { token }
  );
}
