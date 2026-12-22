import { AGENTS_EVAL_SPEC } from './evals/specs-agents';
import { GUARDRAILS_EVAL_SPEC } from './evals/specs-guardrails';
import { MCP_EVAL_SPEC } from './evals/specs-mcp';
import { MEMORY_EVAL_SPEC } from './evals/specs-memory';
import { ONTOLOGY_EVAL_SPEC } from './evals/specs-ontology';
import { RAG_EVAL_SPEC } from './evals/specs-rag';
import { TELEMETRY_EVAL_SPEC } from './evals/specs-telemetry';
import type { EvalComponentSpec } from './evals/types';

export { resolveComponentEval, resolveStatShipGates } from './evals/resolver';
export { STAT_SHIP_GATE_SPECS } from './evals/stat-gates';
export {
  formatEvalMetric,
  type ComponentMetricGroupSpec,
  type ComponentMetricSpec,
  type ComponentSubModule,
  type EvalComponentId,
  type EvalComponentSpec,
  type EvalTabId,
  type MetricFormat,
  type MetricVerdict,
  type ResolvedComponentEval,
  type ResolvedHeroDial,
  type ResolvedMetric,
} from './evals/types';

/**
 * Application-component evaluation specifications covering every core Optz-Spark subsystem:
 * MCP Servers, Agent Swarm, Hybrid RAG, Spark Ontology, Bi-Temporal Memory,
 * Event Telemetry, and Ask AI & Guardrails.
 */
export const EVAL_COMPONENTS: readonly EvalComponentSpec[] = [
  MCP_EVAL_SPEC,
  AGENTS_EVAL_SPEC,
  RAG_EVAL_SPEC,
  ONTOLOGY_EVAL_SPEC,
  MEMORY_EVAL_SPEC,
  TELEMETRY_EVAL_SPEC,
  GUARDRAILS_EVAL_SPEC,
];
