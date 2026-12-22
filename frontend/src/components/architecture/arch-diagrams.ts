/**
 * Architecture blueprint registry and deployment-mode resolver.
 */

import { ASK_AI_DIAGRAM } from './diagrams/ask-ai';
import { applyAwsArchitectureOverride } from './diagrams/aws-overrides';
import { EVALS_DIAGRAM } from './diagrams/evals';
import { MCP_DIAGRAM } from './diagrams/mcp';
import { MEMORY_DIAGRAM } from './diagrams/memory';
import { ONTOLOGY_DIAGRAM } from './diagrams/ontology';
import { OVERVIEW_DIAGRAM } from './diagrams/overview';
import { RAG_DIAGRAM } from './diagrams/rag';
import { SWARM_DIAGRAM } from './diagrams/swarm';
import type {
  ArchitectureDeploymentMode,
  ArchitectureDiagramId,
  ArchitectureDiagramSpec,
} from './diagrams/types';

export type {
  ArchitectureDeploymentMode,
  ArchitectureDiagramId,
  ArchitectureDiagramSpec,
  DiagramArrow,
  DiagramBridgeLabel,
  DiagramCurve,
  DiagramNode,
  DiagramSheet,
} from './diagrams/types';

export const ARCHITECTURE_DIAGRAMS: readonly ArchitectureDiagramSpec[] = [
  OVERVIEW_DIAGRAM,
  SWARM_DIAGRAM,
  ASK_AI_DIAGRAM,
  MCP_DIAGRAM,
  RAG_DIAGRAM,
  MEMORY_DIAGRAM,
  ONTOLOGY_DIAGRAM,
  EVALS_DIAGRAM,
];

/**
 * Resolve an architecture diagram spec for either the local OSS stack or
 * its managed AWS Cloud deployment equivalent while preserving exact layout.
 */
export function resolveArchitectureDiagram(
  id: ArchitectureDiagramId,
  deployMode: ArchitectureDeploymentMode
): ArchitectureDiagramSpec | undefined {
  return applyAwsArchitectureOverride(ARCHITECTURE_DIAGRAMS, id, deployMode);
}
