'use client';

import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  ChevronDown,
  ChevronRight,
  Flame,
  Maximize2,
  Scale,
  ShieldAlert,
  ShieldCheck,
  SlidersHorizontal,
  Wrench,
  ZoomIn,
  ZoomOut,
  type LucideIcon,
} from 'lucide-react';
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type MouseEvent as ReactMouseEvent,
  type ReactElement,
  type WheelEvent as ReactWheelEvent,
} from 'react';

import {
  ArchGlyph,
  getGlyphSwatches,
  type ArchGlyphName,
  type GlyphTone,
} from '@/components/architecture/ArchGlyphs';
import { useTheme } from '@/lib/theme';
import type {
  OntologyConflictEdge,
  OntologyDependencyEdge,
  OntologyNodeType,
} from '@/lib/types';

interface OntologyConflictGraphProps {
  source: string;
  sparkVersion: string;
  stats: Record<string, number>;
  dependencies: readonly OntologyDependencyEdge[];
  conflicts: readonly OntologyConflictEdge[];
}

type TopicId =
  'bn01' | 'bn02' | 'bn04' | 'bn06' | 'bn09' | 'bn10' | 'guardrails';

type InspectorTab = 'node' | 'shacl';

interface NeoNode {
  id: string;
  label: string;
  sublabel: string;
  fullName: string;
  nodeType: OntologyNodeType;
  description: string;
  properties: Record<string, string>;
  x: number;
  y: number;
  r: number;
}

interface NeoEdge {
  id: string;
  source: string;
  target: string;
  relation: string;
  curve?: number;
}

interface OntologyTopicGraph {
  id: TopicId;
  shortLabel: string;
  cypher: string;
  defaultSelectedId: string;
  nodes: readonly NeoNode[];
  edges: readonly NeoEdge[];
}

const CANVAS_W = 980;
const CANVAS_H = 540;

const NODE_STYLE: Record<
  OntologyNodeType,
  { badge: string; icon: LucideIcon; glyph: ArchGlyphName; tone: GlyphTone }
> = {
  Symptom: {
    badge: ':Symptom',
    icon: AlertTriangle,
    glyph: 'diagnostics',
    tone: 'terracotta',
  },
  RootCause: {
    badge: ':RootCause',
    icon: Flame,
    glyph: 'ontology',
    tone: 'plum',
  },
  Action: {
    badge: ':Action',
    icon: Wrench,
    glyph: 'patch',
    tone: 'teal',
  },
  SparkConfig: {
    badge: ':SparkConfig',
    icon: SlidersHorizontal,
    glyph: 'shacl',
    tone: 'sage',
  },
  Tradeoff: {
    badge: ':Tradeoff',
    icon: Scale,
    glyph: 'guard',
    tone: 'sand',
  },
};

function shortConfigKey(key: string): string {
  return key
    .replace(/^spark\.sql\.adaptive\.coalescePartitions\./, 'coalesce.')
    .replace(/^spark\.sql\.adaptive\.skewJoin\./, 'skewJoin.')
    .replace(/^spark\.sql\.adaptive\./, 'aqe.')
    .replace(/^spark\.sql\.execution\./, 'exec.')
    .replace(/^spark\.sql\./, 'sql.')
    .replace(/^spark\.dynamicAllocation\./, 'dra.')
    .replace(/^spark\.memory\./, 'mem.')
    .replace(/^spark\./, '');
}

const TOPIC_GRAPHS: readonly OntologyTopicGraph[] = [
  {
    id: 'bn01',
    shortLabel: 'Data Skew',
    cypher:
      'MATCH (s:Symptom {name:"Task Duration Skew"})-[:INDICATES]->(r:RootCause)-[:RESOLVED_BY]->(a:Action)-[:TUNES]->(c:SparkConfig) RETURN s,r,a,c',
    defaultSelectedId: 'rc-bn01',
    nodes: [
      {
        id: 'sym-dr01',
        label: 'Skew Signal',
        sublabel: 'Task Duration',
        fullName: 'Data Skew & Straggler Tasks',
        nodeType: 'Symptom',
        description:
          'Max/P50 task duration >= 2.5x or shuffle-read skew >= 3x inside a single stage.',
        properties: { signal: 'Task Duration Skew', severity: 'CRITICAL', table: 'tasks' },
        x: 112,
        y: 235,
        r: 34,
      },
      {
        id: 'rc-bn01',
        label: 'Data Skew',
        sublabel: 'Hot Key Skew',
        fullName: 'Hot Key Partition Skew & Unsplit Stragglers',
        nodeType: 'RootCause',
        description:
          'Hash partitioning routes skewed keys and NULLs to one reducer while AQE skew split is off.',
        properties: { category: 'Data Skew & Stragglers', spark: '3.5.x' },
        x: 326,
        y: 235,
        r: 38,
      },
      {
        id: 'act-bn01',
        label: 'AQE Skew Split',
        sublabel: 'Hybrid Action',
        fullName: 'Enable & Calibrate AQE Skew Join',
        nodeType: 'Action',
        description:
          'Enable AQE skewJoin and set skewedPartitionThresholdInBytes above advisoryPartitionSizeInBytes.',
        properties: { type: 'HYBRID', priority: '1' },
        x: 548,
        y: 235,
        r: 36,
      },
      {
        id: 'cfg-aqe',
        label: 'aqe.enabled',
        sublabel: 'true',
        fullName: 'spark.sql.adaptive.enabled',
        nodeType: 'SparkConfig',
        description:
          'Master Adaptive Query Execution switch required by skewJoin and coalescing.',
        properties: { default: 'true', scope: 'RUNTIME' },
        x: 822,
        y: 102,
        r: 32,
      },
      {
        id: 'cfg-skew',
        label: 'skewJoin.enabled',
        sublabel: 'true',
        fullName: 'spark.sql.adaptive.skewJoin.enabled',
        nodeType: 'SparkConfig',
        description:
          'Splits oversized sort-merge join partitions into smaller sub-tasks at runtime.',
        properties: { default: 'true', scope: 'RUNTIME' },
        x: 822,
        y: 245,
        r: 32,
      },
      {
        id: 'cfg-thresh',
        label: 'skewThreshold',
        sublabel: '> advisorySize',
        fullName: 'spark.sql.adaptive.skewJoin.skewedPartitionThresholdInBytes',
        nodeType: 'SparkConfig',
        description:
          'Minimum partition byte size treated as skewed; SHACL enforces strictly > advisorySize.',
        properties: { default: '256m', invariant: '> advisoryPartitionSize' },
        x: 822,
        y: 392,
        r: 32,
      },
      {
        id: 'trd-bn01',
        label: 'Side Replication',
        sublabel: 'MEDIUM risk',
        fullName: 'Opposite-Side Partition Replication',
        nodeType: 'Tradeoff',
        description:
          'Splitting skewed partitions replicates matching opposite-side shuffle blocks.',
        properties: { risk: 'MEDIUM', resource: 'network_shuffle_read' },
        x: 548,
        y: 405,
        r: 30,
      },
    ],
    edges: [
      {
        id: 'e1',
        source: 'sym-dr01',
        target: 'rc-bn01',
        relation: 'INDICATES',
        curve: 0,
      },
      {
        id: 'e2',
        source: 'rc-bn01',
        target: 'act-bn01',
        relation: 'RESOLVED_BY',
        curve: 0,
      },
      {
        id: 'e3',
        source: 'act-bn01',
        target: 'cfg-aqe',
        relation: 'TUNES',
        curve: -16,
      },
      {
        id: 'e4',
        source: 'act-bn01',
        target: 'cfg-skew',
        relation: 'TUNES',
        curve: 0,
      },
      {
        id: 'e5',
        source: 'act-bn01',
        target: 'cfg-thresh',
        relation: 'TUNES',
        curve: 16,
      },
      {
        id: 'e6',
        source: 'cfg-skew',
        target: 'cfg-aqe',
        relation: 'DEPENDS_ON',
        curve: 66,
      },
      {
        id: 'e7',
        source: 'cfg-thresh',
        target: 'cfg-skew',
        relation: 'DEPENDS_ON',
        curve: 66,
      },
      {
        id: 'e8',
        source: 'act-bn01',
        target: 'trd-bn01',
        relation: 'INCURS',
        curve: 0,
      },
    ],
  },
  {
    id: 'bn02',
    shortLabel: 'Disk Spill',
    cypher:
      'MATCH (s:Symptom {name:"Execution Disk Spill"})-[:INDICATES]->(r:RootCause)-[:RESOLVED_BY]->(a:Action)-[:TUNES]->(c:SparkConfig) RETURN s,r,a,c',
    defaultSelectedId: 'rc-bn02',
    nodes: [
      {
        id: 'sym-dr02',
        label: 'Spill Signal',
        sublabel: 'Disk Spill',
        fullName: 'Execution Memory & Disk Spill',
        nodeType: 'Symptom',
        description:
          'Significant disk_bytes_spilled or memory_bytes_spilled during sort or aggregate stages.',
        properties: { signal: 'Execution Disk Spill', severity: 'CRITICAL', table: 'tasks' },
        x: 112,
        y: 235,
        r: 34,
      },
      {
        id: 'rc-bn02',
        label: 'Disk Spill',
        sublabel: 'RAM Exhaustion',
        fullName: 'Execution Memory Pool Exhaustion',
        nodeType: 'RootCause',
        description:
          'Undersized shuffle partitions or high storageFraction starve Tungsten execution memory.',
        properties: { category: 'Memory & Disk Spill', spark: '3.5.x' },
        x: 326,
        y: 235,
        r: 38,
      },
      {
        id: 'act-bn02',
        label: 'Rebalance RAM',
        sublabel: 'Hybrid Action',
        fullName: 'Increase Parallelism & Rebalance Unified Memory',
        nodeType: 'Action',
        description:
          'Raise shuffle parallelism with AQE coalescing and lower storageFraction to free execution pool.',
        properties: { type: 'HYBRID', priority: '1' },
        x: 548,
        y: 235,
        r: 36,
      },
      {
        id: 'cfg-memfrac',
        label: 'memory.fraction',
        sublabel: '0.65',
        fullName: 'spark.memory.fraction',
        nodeType: 'SparkConfig',
        description:
          'Fraction of JVM heap reserved for unified execution and storage memory pools.',
        properties: { default: '0.6', scope: 'STATIC' },
        x: 822,
        y: 102,
        r: 32,
      },
      {
        id: 'cfg-storfrac',
        label: 'storageFraction',
        sublabel: '0.30 (<= 0.5)',
        fullName: 'spark.memory.storageFraction',
        nodeType: 'SparkConfig',
        description:
          'Immune storage pool share; setting >= 0.70 triggers CNF-12 starvation conflict.',
        properties: { default: '0.5', invariant: '<= 0.5 for shuffles' },
        x: 822,
        y: 245,
        r: 32,
      },
      {
        id: 'cfg-coal',
        label: 'coalesce.enabled',
        sublabel: 'true',
        fullName: 'spark.sql.adaptive.coalescePartitions.enabled',
        nodeType: 'SparkConfig',
        description:
          'Allows high initial partitions without leaving tiny reducer tasks behind.',
        properties: { default: 'true', scope: 'RUNTIME' },
        x: 822,
        y: 392,
        r: 32,
      },
      {
        id: 'trd-bn02',
        label: 'Task Overhead',
        sublabel: 'LOW risk',
        fullName: 'Excess Partition Scheduler Overhead',
        nodeType: 'Tradeoff',
        description:
          'Pair higher initialPartitionNum with AQE coalescing so scheduler latency stays low.',
        properties: { risk: 'LOW', resource: 'driver_scheduler' },
        x: 548,
        y: 405,
        r: 30,
      },
    ],
    edges: [
      {
        id: 'e1',
        source: 'sym-dr02',
        target: 'rc-bn02',
        relation: 'INDICATES',
        curve: 0,
      },
      {
        id: 'e2',
        source: 'rc-bn02',
        target: 'act-bn02',
        relation: 'RESOLVED_BY',
        curve: 0,
      },
      {
        id: 'e3',
        source: 'act-bn02',
        target: 'cfg-memfrac',
        relation: 'TUNES',
        curve: -18,
      },
      {
        id: 'e4',
        source: 'act-bn02',
        target: 'cfg-storfrac',
        relation: 'TUNES',
        curve: 0,
      },
      {
        id: 'e5',
        source: 'act-bn02',
        target: 'cfg-coal',
        relation: 'TUNES',
        curve: 18,
      },
      {
        id: 'e6',
        source: 'cfg-storfrac',
        target: 'cfg-memfrac',
        relation: 'CONFLICTS_WITH',
        curve: 62,
      },
      {
        id: 'e7',
        source: 'act-bn02',
        target: 'trd-bn02',
        relation: 'INCURS',
        curve: 0,
      },
    ],
  },
  {
    id: 'bn04',
    shortLabel: 'Broadcast Join',
    cypher:
      'MATCH (s:Symptom {name:"Missed Broadcast Join"})-[:INDICATES]->(r:RootCause)-[:RESOLVED_BY]->(a:Action)-[:TUNES]->(c:SparkConfig) RETURN s,r,a,c',
    defaultSelectedId: 'rc-bn04',
    nodes: [
      {
        id: 'sym-dr06',
        label: 'SMJ Signal',
        sublabel: 'Missed BHJ',
        fullName: 'Missed Broadcast Join Opportunity',
        nodeType: 'Symptom',
        description:
          'SortMergeJoin ran despite a small build table well under 100 MiB.',
        properties: { signal: 'Missed Broadcast Join', severity: 'HIGH', table: 'sql_plans' },
        x: 112,
        y: 235,
        r: 34,
      },
      {
        id: 'rc-bn04',
        label: 'Missed BHJ',
        sublabel: 'Threshold Cap',
        fullName: 'Suboptimal Broadcast Join Threshold',
        nodeType: 'RootCause',
        description:
          'Small dimension tables exceed the 10 MiB default threshold causing full sort-merge shuffle.',
        properties: { category: 'Missed Broadcast Join', hard_cap: '8 GB / 512M rows' },
        x: 326,
        y: 235,
        r: 38,
      },
      {
        id: 'act-bn04',
        label: 'Broadcast Hash',
        sublabel: 'Hybrid Action',
        fullName: 'Raise Broadcast Threshold & Local Shuffle Reader',
        nodeType: 'Action',
        description:
          'Align static and adaptive broadcast thresholds strictly under driver heap budget.',
        properties: { type: 'HYBRID', priority: '1' },
        x: 548,
        y: 235,
        r: 36,
      },
      {
        id: 'cfg-bhj',
        label: 'autoBroadcast',
        sublabel: '64m (<= 8g)',
        fullName: 'spark.sql.autoBroadcastJoinThreshold',
        nodeType: 'SparkConfig',
        description:
          'Static max byte size for broadcasting a table to all worker nodes.',
        properties: { default: '10m', invariant: '<= 8g hard cap' },
        x: 822,
        y: 115,
        r: 32,
      },
      {
        id: 'cfg-aqebhj',
        label: 'aqe.autoBroadcast',
        sublabel: '64m',
        fullName: 'spark.sql.adaptive.autoBroadcastJoinThreshold',
        nodeType: 'SparkConfig',
        description:
          'Runtime AQE broadcast threshold; must stay aligned with static threshold (CNF-05).',
        properties: { default: 'fallback static', scope: 'RUNTIME' },
        x: 822,
        y: 255,
        r: 32,
      },
      {
        id: 'cfg-local',
        label: 'localShuffleReader',
        sublabel: 'true',
        fullName: 'spark.sql.adaptive.localShuffleReader.enabled',
        nodeType: 'SparkConfig',
        description:
          'Reads shuffle files locally when AQE converts SortMergeJoin into BroadcastHashJoin.',
        properties: { default: 'true', requires: 'aqe.enabled' },
        x: 822,
        y: 392,
        r: 32,
      },
      {
        id: 'trd-bn04',
        label: 'Driver Heap OOM',
        sublabel: 'HIGH risk',
        fullName: 'Driver Heap Expansion On Broadcast',
        nodeType: 'Tradeoff',
        description:
          'HashedRelation expands 3x-8x over Parquet size; keep under 10% of driver heap.',
        properties: { risk: 'HIGH', resource: 'driver_heap' },
        x: 548,
        y: 405,
        r: 30,
      },
    ],
    edges: [
      {
        id: 'e1',
        source: 'sym-dr06',
        target: 'rc-bn04',
        relation: 'INDICATES',
        curve: 0,
      },
      {
        id: 'e2',
        source: 'rc-bn04',
        target: 'act-bn04',
        relation: 'RESOLVED_BY',
        curve: 0,
      },
      {
        id: 'e3',
        source: 'act-bn04',
        target: 'cfg-bhj',
        relation: 'TUNES',
        curve: -18,
      },
      {
        id: 'e4',
        source: 'act-bn04',
        target: 'cfg-aqebhj',
        relation: 'TUNES',
        curve: 0,
      },
      {
        id: 'e5',
        source: 'act-bn04',
        target: 'cfg-local',
        relation: 'TUNES',
        curve: 18,
      },
      {
        id: 'e6',
        source: 'cfg-bhj',
        target: 'cfg-aqebhj',
        relation: 'CONFLICTS_WITH',
        curve: 62,
      },
      {
        id: 'e7',
        source: 'act-bn04',
        target: 'trd-bn04',
        relation: 'INCURS',
        curve: 0,
      },
    ],
  },
  {
    id: 'bn06',
    shortLabel: 'Small Files',
    cypher:
      'MATCH (s:Symptom {name:"Small Input Files Scan"})-[:INDICATES]->(r:RootCause)-[:RESOLVED_BY]->(a:Action)-[:TUNES]->(c:SparkConfig) RETURN s,r,a,c',
    defaultSelectedId: 'rc-bn06',
    nodes: [
      {
        id: 'sym-dr10',
        label: 'Tiny Tasks',
        sublabel: 'Small Files',
        fullName: 'Small Input Files & Excess Read Tasks',
        nodeType: 'Symptom',
        description:
          'Hundreds of tiny Parquet scan tasks spend wall time in S3 open cost & scheduler delay.',
        properties: { signal: 'Small Input Files Scan', severity: 'HIGH', table: 'tasks' },
        x: 112,
        y: 235,
        r: 34,
      },
      {
        id: 'rc-bn06',
        label: 'Small Files',
        sublabel: 'Task Bloat',
        fullName: 'Uncompacted Input Files & Tiny Partitions',
        nodeType: 'RootCause',
        description:
          'Tiny maxPartitionBytes and zero openCostInBytes spawn excessive short scan tasks.',
        properties: { category: 'Small Files Scan', spark: '3.5.x' },
        x: 326,
        y: 235,
        r: 38,
      },
      {
        id: 'act-bn06',
        label: 'Bin-Pack Files',
        sublabel: 'Hybrid Action',
        fullName: 'Bin-Pack Small Input Files & Coalesce',
        nodeType: 'Action',
        description:
          'Restore 128 MB maxPartitionBytes and 4 MB openCostInBytes with AQE coalescing.',
        properties: { type: 'HYBRID', priority: '1' },
        x: 548,
        y: 235,
        r: 36,
      },
      {
        id: 'cfg-maxpart',
        label: 'maxPartBytes',
        sublabel: '128m',
        fullName: 'spark.sql.files.maxPartitionBytes',
        nodeType: 'SparkConfig',
        description:
          'Target byte budget packed into each input file partition.',
        properties: { default: '128m', scope: 'RUNTIME' },
        x: 822,
        y: 115,
        r: 32,
      },
      {
        id: 'cfg-opencost',
        label: 'openCostInBytes',
        sublabel: '4m',
        fullName: 'spark.sql.files.openCostInBytes',
        nodeType: 'SparkConfig',
        description:
          'Estimated byte cost per file open so small files pack cleanly together.',
        properties: { default: '4m', scope: 'RUNTIME' },
        x: 822,
        y: 255,
        r: 32,
      },
      {
        id: 'cfg-parfirst',
        label: 'parallelismFirst',
        sublabel: 'false',
        fullName: 'spark.sql.adaptive.coalescePartitions.parallelismFirst',
        nodeType: 'SparkConfig',
        description:
          'Must be false so AQE merges tiny partitions up to advisory size (CNF-03).',
        properties: { default: 'true', invariant: 'false for compaction' },
        x: 822,
        y: 392,
        r: 32,
      },
      {
        id: 'trd-bn06',
        label: 'Compaction I/O',
        sublabel: 'LOW risk',
        fullName: 'Compaction Compute Cost',
        nodeType: 'Tradeoff',
        description:
          'Target 128 MB - 512 MB Parquet files rather than single-file coalesce(1).',
        properties: { risk: 'LOW', resource: 'storage_io' },
        x: 548,
        y: 405,
        r: 30,
      },
    ],
    edges: [
      {
        id: 'e1',
        source: 'sym-dr10',
        target: 'rc-bn06',
        relation: 'INDICATES',
        curve: 0,
      },
      {
        id: 'e2',
        source: 'rc-bn06',
        target: 'act-bn06',
        relation: 'RESOLVED_BY',
        curve: 0,
      },
      {
        id: 'e3',
        source: 'act-bn06',
        target: 'cfg-maxpart',
        relation: 'TUNES',
        curve: -18,
      },
      {
        id: 'e4',
        source: 'act-bn06',
        target: 'cfg-opencost',
        relation: 'TUNES',
        curve: 0,
      },
      {
        id: 'e5',
        source: 'act-bn06',
        target: 'cfg-parfirst',
        relation: 'TUNES',
        curve: 18,
      },
      {
        id: 'e6',
        source: 'act-bn06',
        target: 'trd-bn06',
        relation: 'INCURS',
        curve: 0,
      },
    ],
  },
  {
    id: 'bn09',
    shortLabel: 'Python UDF',
    cypher:
      'MATCH (s:Symptom {name:"Unvectorized Python UDF"})-[:INDICATES]->(r:RootCause)-[:RESOLVED_BY]->(a:Action)-[:TUNES]->(c:SparkConfig) RETURN s,r,a,c',
    defaultSelectedId: 'rc-bn09',
    nodes: [
      {
        id: 'sym-dr12',
        label: 'UDF Signal',
        sublabel: 'Slow UDF',
        fullName: 'Row-by-Row Python UDF Serialization',
        nodeType: 'Symptom',
        description:
          'BatchEvalPython serializes pickled rows over socket IPC with Arrow disabled.',
        properties: { signal: 'Unvectorized Python UDF', severity: 'HIGH', table: 'sql_plans' },
        x: 112,
        y: 235,
        r: 34,
      },
      {
        id: 'rc-bn09',
        label: 'Python UDF',
        sublabel: 'Pickled IPC',
        fullName: 'Row-by-Row Pickled Python UDF Overhead',
        nodeType: 'RootCause',
        description:
          'JVM threads stall waiting on pickled Python worker IPC because Arrow UDF defaults false.',
        properties: { category: 'Unvectorized Python UDF', spark: '3.5.x' },
        x: 326,
        y: 235,
        r: 38,
      },
      {
        id: 'act-bn09',
        label: 'Arrow UDF',
        sublabel: 'Hybrid Action',
        fullName: 'Enable Arrow Python UDFs or Native SQL',
        nodeType: 'Action',
        description:
          'Enable Spark 3.5 Arrow columnar batching for Python UDFs and Kryo serialization.',
        properties: { type: 'HYBRID', priority: '1' },
        x: 548,
        y: 235,
        r: 36,
      },
      {
        id: 'cfg-arrowudf',
        label: 'pythonUDF.arrow',
        sublabel: 'true',
        fullName: 'spark.sql.execution.pythonUDF.arrow.enabled',
        nodeType: 'SparkConfig',
        description:
          'Enables Spark 3.5 Apache Arrow vectorized execution for standard Python UDFs.',
        properties: { default: 'false', requires: 'arrow.pyspark.enabled' },
        x: 822,
        y: 115,
        r: 32,
      },
      {
        id: 'cfg-arrowpy',
        label: 'arrow.pyspark',
        sublabel: 'true',
        fullName: 'spark.sql.execution.arrow.pyspark.enabled',
        nodeType: 'SparkConfig',
        description:
          'Enables PyArrow columnar exchange across JVM and Python workers (DEP-15).',
        properties: { default: 'false', scope: 'RUNTIME' },
        x: 822,
        y: 255,
        r: 32,
      },
      {
        id: 'cfg-kryo',
        label: 'KryoSerializer',
        sublabel: 'compact',
        fullName: 'spark.serializer',
        nodeType: 'SparkConfig',
        description:
          'Replaces verbose JavaSerializer with compact Kryo binary serialization.',
        properties: { default: 'JavaSerializer', scope: 'STATIC' },
        x: 822,
        y: 392,
        r: 32,
      },
      {
        id: 'trd-bn09',
        label: 'Arrow Coercion',
        sublabel: 'MEDIUM risk',
        fullName: 'Strict Arrow Type Coercion',
        nodeType: 'Tradeoff',
        description:
          'Arrow enforces stricter schema coercion than pickled UDFs; validate nulls in staging.',
        properties: { risk: 'MEDIUM', resource: 'udf_correctness' },
        x: 548,
        y: 405,
        r: 30,
      },
    ],
    edges: [
      {
        id: 'e1',
        source: 'sym-dr12',
        target: 'rc-bn09',
        relation: 'INDICATES',
        curve: 0,
      },
      {
        id: 'e2',
        source: 'rc-bn09',
        target: 'act-bn09',
        relation: 'RESOLVED_BY',
        curve: 0,
      },
      {
        id: 'e3',
        source: 'act-bn09',
        target: 'cfg-arrowudf',
        relation: 'TUNES',
        curve: -18,
      },
      {
        id: 'e4',
        source: 'act-bn09',
        target: 'cfg-arrowpy',
        relation: 'TUNES',
        curve: 0,
      },
      {
        id: 'e5',
        source: 'act-bn09',
        target: 'cfg-kryo',
        relation: 'TUNES',
        curve: 18,
      },
      {
        id: 'e6',
        source: 'cfg-arrowudf',
        target: 'cfg-arrowpy',
        relation: 'DEPENDS_ON',
        curve: 62,
      },
      {
        id: 'e7',
        source: 'act-bn09',
        target: 'trd-bn09',
        relation: 'INCURS',
        curve: 0,
      },
    ],
  },
  {
    id: 'bn10',
    shortLabel: 'Cache Pressure',
    cypher:
      'MATCH (s:Symptom {name:"Excessive Cache Storage"})-[:INDICATES]->(r:RootCause)-[:RESOLVED_BY]->(a:Action)-[:TUNES]->(c:SparkConfig) RETURN s,r,a,c',
    defaultSelectedId: 'rc-bn10',
    nodes: [
      {
        id: 'sym-dr13',
        label: 'Cache Signal',
        sublabel: 'Cache Bloat',
        fullName: 'Cache Misuse & Storage Starvation',
        nodeType: 'Symptom',
        description:
          'Unpersisted MEMORY_ONLY RDD blocks pin storage RAM and trigger execution spills.',
        properties: {
          signal: 'Excessive Cache Storage',
          severity: 'HIGH',
          table: 'storage_blocks',
        },
        x: 112,
        y: 235,
        r: 34,
      },
      {
        id: 'rc-bn10',
        label: 'Cache Leak',
        sublabel: 'Storage Bloat',
        fullName: 'Unpersisted MEMORY_ONLY Cache Starvation',
        nodeType: 'RootCause',
        description:
          'Deserialized Java caches pinned up to storageFraction cannot be evicted by shuffles.',
        properties: { category: 'Cache Storage Pressure', spark: '3.5.x' },
        x: 326,
        y: 235,
        r: 38,
      },
      {
        id: 'act-bn10',
        label: 'Fix Cache',
        sublabel: 'Hybrid Action',
        fullName: 'Use Serialized Storage & Unpersist',
        nodeType: 'Action',
        description:
          'Switch to MEMORY_AND_DISK_SER, lower storageFraction to 0.35, and unpersist after reuse.',
        properties: { type: 'HYBRID', priority: '1' },
        x: 548,
        y: 235,
        r: 36,
      },
      {
        id: 'cfg-sf',
        label: 'storageFraction',
        sublabel: '0.35',
        fullName: 'spark.memory.storageFraction',
        nodeType: 'SparkConfig',
        description:
          'Lowers immune storage ceiling so shuffle & sort execution memory reclaims heap.',
        properties: { default: '0.5', invariant: '<= 0.5' },
        x: 822,
        y: 145,
        r: 32,
      },
      {
        id: 'cfg-ser',
        label: 'KryoSerializer',
        sublabel: 'serialized',
        fullName: 'spark.serializer',
        nodeType: 'SparkConfig',
        description:
          'Compacts MEMORY_AND_DISK_SER partitions by 2x-5x vs deserialized JVM objects.',
        properties: { default: 'JavaSerializer', scope: 'STATIC' },
        x: 822,
        y: 335,
        r: 32,
      },
      {
        id: 'trd-bn10',
        label: 'Deser CPU',
        sublabel: 'LOW risk',
        fullName: 'Serialized Cache Deserialization CPU',
        nodeType: 'Tradeoff',
        description:
          'MEMORY_AND_DISK_SER trades modest CPU deserialization for major heap savings.',
        properties: { risk: 'LOW', resource: 'executor_cpu' },
        x: 548,
        y: 405,
        r: 30,
      },
    ],
    edges: [
      {
        id: 'e1',
        source: 'sym-dr13',
        target: 'rc-bn10',
        relation: 'INDICATES',
        curve: 0,
      },
      {
        id: 'e2',
        source: 'rc-bn10',
        target: 'act-bn10',
        relation: 'RESOLVED_BY',
        curve: 0,
      },
      {
        id: 'e3',
        source: 'act-bn10',
        target: 'cfg-sf',
        relation: 'TUNES',
        curve: -14,
      },
      {
        id: 'e4',
        source: 'act-bn10',
        target: 'cfg-ser',
        relation: 'TUNES',
        curve: 14,
      },
      {
        id: 'e5',
        source: 'act-bn10',
        target: 'trd-bn10',
        relation: 'INCURS',
        curve: 0,
      },
    ],
  },
  {
    id: 'guardrails',
    shortLabel: 'SHACL Guardrails',
    cypher:
      'MATCH (a:SparkConfig)-[r:DEPENDS_ON|CONFLICTS_WITH]->(b:SparkConfig) RETURN a,r,b',
    defaultSelectedId: 'g-aqe',
    nodes: [
      {
        id: 'g-aqe',
        label: 'aqe.enabled',
        sublabel: 'AQE Root Switch',
        fullName: 'spark.sql.adaptive.enabled',
        nodeType: 'Action',
        description:
          'Master dependency hub required by skewJoin, coalescePartitions, and localShuffleReader.',
        properties: { required_by: '7 AQE keys', scope: 'RUNTIME' },
        x: 490,
        y: 78,
        r: 36,
      },
      {
        id: 'g-skew',
        label: 'skewJoin.enabled',
        sublabel: 'DEP-05',
        fullName: 'spark.sql.adaptive.skewJoin.enabled',
        nodeType: 'SparkConfig',
        description: 'Silent no-op if spark.sql.adaptive.enabled is false.',
        properties: { depends_on: 'aqe.enabled', scope: 'RUNTIME' },
        x: 215,
        y: 224,
        r: 32,
      },
      {
        id: 'g-coal',
        label: 'coalesce.enabled',
        sublabel: 'DEP-01',
        fullName: 'spark.sql.adaptive.coalescePartitions.enabled',
        nodeType: 'SparkConfig',
        description:
          'Required by parallelismFirst, minPartitionSize, and initialPartitionNum.',
        properties: { depends_on: 'aqe.enabled', scope: 'RUNTIME' },
        x: 490,
        y: 224,
        r: 32,
      },
      {
        id: 'g-memfrac',
        label: 'memory.fraction',
        sublabel: 'Unified Pool',
        fullName: 'spark.memory.fraction',
        nodeType: 'SparkConfig',
        description:
          'Total unified execution + storage heap fraction (default 0.60); guards against starvation.',
        properties: { default: '0.60', scope: 'STATIC' },
        x: 785,
        y: 224,
        r: 32,
      },
      {
        id: 'g-skewthr',
        label: 'skewThreshold',
        sublabel: 'CNF-02',
        fullName: 'spark.sql.adaptive.skewJoin.skewedPartitionThresholdInBytes',
        nodeType: 'Tradeoff',
        description:
          'PySHACL blocks patch if <= advisoryPartitionSizeInBytes (CNF-02).',
        properties: { invariant: '> advisoryPartitionSize', rule: 'CNF-02' },
        x: 155,
        y: 382,
        r: 32,
      },
      {
        id: 'g-adv',
        label: 'advisorySize',
        sublabel: 'CNF-02 / CNF-03',
        fullName: 'spark.sql.adaptive.advisoryPartitionSizeInBytes',
        nodeType: 'Symptom',
        description:
          'Target post-shuffle partition size; must stay below skewThreshold and not be masked by parallelismFirst.',
        properties: { conflicts: 'CNF-02, CNF-03', default: '64m' },
        x: 415,
        y: 382,
        r: 32,
      },
      {
        id: 'g-parfirst',
        label: 'parallelismFirst',
        sublabel: 'DEP-03 / CNF-03',
        fullName: 'spark.sql.adaptive.coalescePartitions.parallelismFirst',
        nodeType: 'Tradeoff',
        description:
          'Requires coalescePartitions=true and conflicts with aggressive tiny-task coalescing.',
        properties: { depends_on: 'coalesce.enabled', conflict: 'CNF-03' },
        x: 645,
        y: 382,
        r: 32,
      },
      {
        id: 'g-storfrac',
        label: 'storageFraction',
        sublabel: 'CNF-12 (<= 0.5)',
        fullName: 'spark.memory.storageFraction',
        nodeType: 'Symptom',
        description:
          'Setting storageFraction >= 0.70 starves Tungsten execution memory during shuffles (CNF-12).',
        properties: { invariant: '<= 0.50 for shuffles', rule: 'CNF-12' },
        x: 845,
        y: 382,
        r: 32,
      },
    ],
    edges: [
      {
        id: 'ge1',
        source: 'g-skew',
        target: 'g-aqe',
        relation: 'DEPENDS_ON',
        curve: 0,
      },
      {
        id: 'ge2',
        source: 'g-coal',
        target: 'g-aqe',
        relation: 'DEPENDS_ON',
        curve: 0,
      },
      {
        id: 'ge3',
        source: 'g-skewthr',
        target: 'g-skew',
        relation: 'DEPENDS_ON',
        curve: 0,
      },
      {
        id: 'ge4',
        source: 'g-parfirst',
        target: 'g-coal',
        relation: 'DEPENDS_ON',
        curve: 0,
      },
      {
        id: 'ge5',
        source: 'g-skewthr',
        target: 'g-adv',
        relation: 'CONFLICTS_WITH',
        curve: 0,
      },
      {
        id: 'ge6',
        source: 'g-parfirst',
        target: 'g-adv',
        relation: 'CONFLICTS_WITH',
        curve: 0,
      },
      {
        id: 'ge7',
        source: 'g-storfrac',
        target: 'g-memfrac',
        relation: 'CONFLICTS_WITH',
        curve: 0,
      },
    ],
  },
];

/**
 * Clean, full-brightness Neo4j Circular Knowledge Graph organized by focused Spark 3.5 topics.
 * Zero dimmed/disabled nodes, zero tangled overlaps, draggable circles, and docked inspector.
 */
export function OntologyConflictGraph({
  source,
  sparkVersion,
  stats,
  dependencies,
  conflicts,
}: OntologyConflictGraphProps): ReactElement {
  const { mode } = useTheme();
  const dark = mode === 'dark';
  const swatches = getGlyphSwatches(dark);

  const [topicId, setTopicId] = useState<TopicId>('bn01');
  const [inspectorTab, setInspectorTab] = useState<InspectorTab>('node');
  const [selectedNodeId, setSelectedNodeId] = useState<string>('rc-bn01');
  const [conflictsOpen, setConflictsOpen] = useState<boolean>(true);
  const [dependenciesOpen, setDependenciesOpen] = useState<boolean>(false);
  const [zoom, setZoom] = useState<number>(1);
  const [pan, setPan] = useState<{ x: number; y: number }>({ x: 0, y: 0 });
  const [dragPositions, setDragPositions] = useState<
    Record<string, { x: number; y: number }>
  >({});

  const svgRef = useRef<SVGSVGElement | null>(null);
  const dragRef = useRef<{
    kind: 'node' | 'pan';
    nodeId?: string;
    startX: number;
    startY: number;
    origX: number;
    origY: number;
  } | null>(null);

  const topic = useMemo(
    () => TOPIC_GRAPHS.find((t) => t.id === topicId) ?? TOPIC_GRAPHS[0],
    [topicId]
  );

  useEffect(() => {
    if (!topic) return;
    setDragPositions({});
    setZoom(1);
    setPan({ x: 0, y: 0 });
    setSelectedNodeId(topic.defaultSelectedId);
  }, [topic]);

  const nodes = useMemo(
    () =>
      (topic?.nodes ?? []).map((n) => {
        const moved = dragPositions[n.id];
        return moved ? { ...n, x: moved.x, y: moved.y } : n;
      }),
    [topic, dragPositions]
  );

  const nodeById = useMemo(() => {
    const map = new Map<string, NeoNode>();
    for (const n of nodes) {
      map.set(n.id, n);
    }
    return map;
  }, [nodes]);

  const edges = useMemo(() => topic?.edges ?? [], [topic]);
  const selectedNode = nodeById.get(selectedNodeId) ?? nodes[0] ?? null;

  const selectedRelations = useMemo(() => {
    if (!selectedNode) {
      return { outgoing: [], incoming: [] };
    }
    const outgoing = edges
      .filter((e) => e.source === selectedNode.id)
      .map((e) => ({ edge: e, neighbor: nodeById.get(e.target) ?? null }))
      .filter((item) => item.neighbor !== null);
    const incoming = edges
      .filter((e) => e.target === selectedNode.id)
      .map((e) => ({ edge: e, neighbor: nodeById.get(e.source) ?? null }))
      .filter((item) => item.neighbor !== null);
    return { outgoing, incoming };
  }, [selectedNode, edges, nodeById]);

  const clientToSvgScale = (): number => {
    const rect = svgRef.current?.getBoundingClientRect();
    if (!rect || rect.width === 0) return 1;
    return CANVAS_W / rect.width / zoom;
  };

  const handleCanvasMouseDown = (e: ReactMouseEvent<SVGSVGElement>): void => {
    if ((e.target as HTMLElement).closest('[data-neo4j-node="true"]')) {
      return;
    }
    dragRef.current = {
      kind: 'pan',
      startX: e.clientX,
      startY: e.clientY,
      origX: pan.x,
      origY: pan.y,
    };
  };

  const handleNodeMouseDown = (
    e: ReactMouseEvent<SVGGElement>,
    node: NeoNode
  ): void => {
    e.stopPropagation();
    dragRef.current = {
      kind: 'node',
      nodeId: node.id,
      startX: e.clientX,
      startY: e.clientY,
      origX: node.x,
      origY: node.y,
    };
  };

  const handleMouseMove = (e: ReactMouseEvent<SVGSVGElement>): void => {
    const drag = dragRef.current;
    if (!drag) return;
    const scale = clientToSvgScale();
    const dx = (e.clientX - drag.startX) * scale;
    const dy = (e.clientY - drag.startY) * scale;
    if (drag.kind === 'pan') {
      setPan({ x: drag.origX + dx, y: drag.origY + dy });
    } else if (drag.kind === 'node' && drag.nodeId) {
      const id = drag.nodeId;
      setDragPositions((prev) => ({
        ...prev,
        [id]: { x: drag.origX + dx, y: drag.origY + dy },
      }));
    }
  };

  const handleMouseUp = (): void => {
    dragRef.current = null;
  };

  const handleWheel = (e: ReactWheelEvent<SVGSVGElement>): void => {
    e.preventDefault();
    const factor = e.deltaY < 0 ? 1.08 : 0.92;
    setZoom((z) =>
      Math.max(0.65, Math.min(1.9, Number((z * factor).toFixed(2))))
    );
  };

  const edgeColor = (relation: string): { stroke: string; marker: string } => {
    if (relation === 'CONFLICTS_WITH') {
      return { stroke: swatches.terracotta.ink, marker: 'neo-arr-terracotta' };
    }
    if (relation === 'INDICATES') {
      return { stroke: swatches.plum.ink, marker: 'neo-arr-plum' };
    }
    if (relation === 'RESOLVED_BY') {
      return { stroke: swatches.teal.ink, marker: 'neo-arr-teal' };
    }
    if (relation === 'INCURS') {
      return { stroke: swatches.sand.ink, marker: 'neo-arr-sand' };
    }
    return { stroke: swatches.sage.ink, marker: 'neo-arr-sage' };
  };

  const selectedMeta = selectedNode ? NODE_STYLE[selectedNode.nodeType] : null;
  const SelectedIcon = selectedMeta?.icon ?? Flame;
  const selectedSwatch = selectedMeta
    ? swatches[selectedMeta.tone]
    : swatches.sage;

  return (
    <div
      className="flex-1 min-h-0 grid grid-cols-1 lg:grid-cols-12 overflow-hidden"
      data-testid="ontology-conflict-graph"
    >
      {/* LEFT MAIN CANVAS (~66%): Clean, Full-Brightness Neo4j Circular Graph */}
      <div className="lg:col-span-8 min-h-[380px] lg:min-h-0 flex flex-col border-b lg:border-b-0 lg:border-r border-[var(--border)] bg-[var(--bg)] relative overflow-hidden">
        {/* Slim Topic Selector Bar */}
        <div className="px-3.5 py-2 border-b border-[var(--hairline)] bg-[var(--surface)] flex items-center justify-between gap-2 flex-wrap shrink-0">
          <div className="flex items-center gap-1.5 flex-wrap">
            {TOPIC_GRAPHS.map((item) => {
              const active = item.id === topicId;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setTopicId(item.id)}
                  data-testid={`ontology-topic-${item.id}`}
                  className={`mono text-[10px] px-2.5 py-1 rounded-[5px] border transition-colors cursor-pointer ${
                    active
                      ? 'bg-[var(--accent-soft)] text-[var(--accent)] border-[var(--accent-border)]'
                      : 'bg-[var(--bg)] text-[var(--muted)] border-[var(--hairline)] hover:text-[var(--ink)] hover:border-[var(--border-strong)]'
                  }`}
                >
                  {item.shortLabel}
                </button>
              );
            })}
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            <button
              type="button"
              onClick={() =>
                setZoom((z) => Math.min(1.9, Number((z * 1.15).toFixed(2))))
              }
              aria-label="Zoom in"
              className="w-6 h-6 rounded-[4px] border border-[var(--border)] bg-[var(--bg)] text-[var(--muted)] hover:text-[var(--ink)] inline-flex items-center justify-center cursor-pointer"
            >
              <ZoomIn className="w-3 h-3" />
            </button>
            <button
              type="button"
              onClick={() =>
                setZoom((z) => Math.max(0.65, Number((z * 0.87).toFixed(2))))
              }
              aria-label="Zoom out"
              className="w-6 h-6 rounded-[4px] border border-[var(--border)] bg-[var(--bg)] text-[var(--muted)] hover:text-[var(--ink)] inline-flex items-center justify-center cursor-pointer"
            >
              <ZoomOut className="w-3 h-3" />
            </button>
            <button
              type="button"
              onClick={() => {
                setZoom(1);
                setPan({ x: 0, y: 0 });
                setDragPositions({});
              }}
              aria-label="Reset view"
              className="w-6 h-6 rounded-[4px] border border-[var(--border)] bg-[var(--bg)] text-[var(--muted)] hover:text-[var(--ink)] inline-flex items-center justify-center cursor-pointer"
            >
              <Maximize2 className="w-3 h-3" />
            </button>
          </div>
        </div>

        {/* Crisp Interactive Neo4j SVG Canvas (100% Full Brightness — Nothing Dimmed!) */}
        <div className="flex-1 min-h-0 relative overflow-hidden">
          <svg
            ref={svgRef}
            viewBox={`0 0 ${CANVAS_W} ${CANVAS_H}`}
            preserveAspectRatio="xMidYMid meet"
            className="w-full h-full block select-none cursor-grab active:cursor-grabbing"
            onMouseDown={handleCanvasMouseDown}
            onMouseMove={handleMouseMove}
            onMouseUp={handleMouseUp}
            onMouseLeave={handleMouseUp}
            onWheel={handleWheel}
          >
            <defs>
              {[
                { id: 'neo-arr-sage', color: swatches.sage.edge },
                { id: 'neo-arr-terracotta', color: swatches.terracotta.edge },
                { id: 'neo-arr-plum', color: swatches.plum.edge },
                { id: 'neo-arr-teal', color: swatches.teal.edge },
                { id: 'neo-arr-sand', color: swatches.sand.edge },
              ].map((m) => (
                <marker
                  key={m.id}
                  id={m.id}
                  viewBox="0 0 10 10"
                  refX="8.5"
                  refY="5"
                  markerWidth="6.5"
                  markerHeight="6.5"
                  orient="auto"
                >
                  <path
                    d="M 1.5 1.8 L 8.5 5 L 1.5 8.2"
                    fill="none"
                    stroke={m.color}
                    strokeWidth="1.8"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                </marker>
              ))}
            </defs>

            <rect
              x="0"
              y="0"
              width={CANVAS_W}
              height={CANVAS_H}
              fill={dark ? '#0A0A0A' : '#F8F3EB'}
            />

            {/* Flat Matte Architecture-Style Sheet Backdrop */}
            <rect
              x="18"
              y="18"
              width={CANVAS_W - 36}
              height={CANVAS_H - 54}
              rx="14"
              fill={dark ? '#111111' : '#FCF8F1'}
              stroke={dark ? 'rgba(255,255,255,0.085)' : 'rgba(35,32,28,0.11)'}
              strokeWidth="1"
            />

            <g
              transform={`translate(${CANVAS_W / 2 + pan.x}, ${CANVAS_H / 2 + pan.y}) scale(${zoom}) translate(${-CANVAS_W / 2}, ${-CANVAS_H / 2})`}
            >
              {/* Properly Anchored Bezier Relationship Edges (Never Cut Through Text) */}
              {edges.map((edge) => {
                const src = nodeById.get(edge.source);
                const dst = nodeById.get(edge.target);
                if (!src || !dst) return null;

                const cdx = dst.x - src.x;
                const cdy = dst.y - src.y;
                const cdist = Math.hypot(cdx, cdy) || 1;
                const nx = -cdy / cdist;
                const ny = cdx / cdist;
                const curve = edge.curve ?? 0;

                // Control point from node centers first so start/end tangents align cleanly.
                const mx = (src.x + dst.x) / 2 + nx * curve;
                const my = (src.y + dst.y) / 2 + ny * curve;

                const portPoint = (
                  node: NeoNode,
                  towardX: number,
                  towardY: number,
                  pad: number
                ): { x: number; y: number } => {
                  const vx = towardX - node.x;
                  const vy = towardY - node.y;
                  const len = Math.hypot(vx, vy) || 1;
                  const ux = vx / len;
                  const uy = vy / len;
                  const rx = Math.max(node.r + 8, 40) + pad;
                  // Reserve extra vertical clearance below node for its 2-line label (y+44..y+62).
                  const ry =
                    uy > 0.25 ? 66 + pad : Math.max(node.r + 6, 36) + pad;
                  const denom = Math.hypot(ux / rx, uy / ry) || 1;
                  const t = 1 / denom;
                  return { x: node.x + ux * t, y: node.y + uy * t };
                };

                const startPt = portPoint(src, mx, my, 2);
                const endPt = portPoint(dst, mx, my, 5);

                const labelX = 0.25 * startPt.x + 0.5 * mx + 0.25 * endPt.x;
                const labelY = 0.25 * startPt.y + 0.5 * my + 0.25 * endPt.y;

                const { stroke, marker } = edgeColor(edge.relation);
                const touchesSelected =
                  selectedNode &&
                  (edge.source === selectedNode.id ||
                    edge.target === selectedNode.id);
                const isConflict = edge.relation === 'CONFLICTS_WITH';
                const sheetBg = dark ? '#111111' : '#FCF8F1';
                const pillW = Math.max(edge.relation.length * 6.2 + 12, 54);

                return (
                  <g key={edge.id}>
                    <path
                      d={`M ${startPt.x.toFixed(1)} ${startPt.y.toFixed(1)} Q ${mx.toFixed(1)} ${my.toFixed(1)} ${endPt.x.toFixed(1)} ${endPt.y.toFixed(1)}`}
                      fill="none"
                      stroke={stroke}
                      strokeWidth={touchesSelected ? 2 : 1.55}
                      strokeLinecap="round"
                      strokeDasharray={isConflict ? '5 4' : undefined}
                      markerEnd={`url(#${marker})`}
                    />
                    <rect
                      x={labelX - pillW / 2}
                      y={labelY - 8.5}
                      width={pillW}
                      height={17}
                      rx={4}
                      fill={sheetBg}
                      stroke={stroke}
                      strokeOpacity={touchesSelected ? 0.55 : 0.28}
                      strokeWidth={0.9}
                    />
                    <text
                      x={labelX}
                      y={labelY + 0.5}
                      textAnchor="middle"
                      dominantBaseline="central"
                      fill={stroke}
                      fontSize={8.5}
                      fontFamily="IBM Plex Mono, monospace"
                      fontWeight={500}
                      letterSpacing="0.06em"
                    >
                      {edge.relation}
                    </text>
                  </g>
                );
              })}

              {/* Architecture-Grade Organic Matte ArchGlyph Circular Nodes */}
              {nodes.map((node) => {
                const style = NODE_STYLE[node.nodeType];
                const sw = swatches[style.tone];
                const isSelected = selectedNode?.id === node.id;

                return (
                  <g
                    key={node.id}
                    data-neo4j-node="true"
                    data-testid={`neo4j-node-${node.id}`}
                    transform={`translate(${node.x}, ${node.y})`}
                    className="cursor-pointer"
                    onMouseDown={(e) => handleNodeMouseDown(e, node)}
                    onClick={(e) => {
                      e.stopPropagation();
                      setSelectedNodeId(node.id);
                      setInspectorTab('node');
                    }}
                  >
                    {/* Subtle Selection Halo Ring */}
                    {isSelected && (
                      <circle
                        r={node.r + 7}
                        fill={sw.halo}
                        stroke={sw.ink}
                        strokeOpacity={0.55}
                        strokeWidth={1.4}
                        strokeDasharray="3 3"
                      />
                    )}

                    {/* Organic Matte ArchGlyph (Exact Architecture Style) */}
                    <ArchGlyph
                      name={style.glyph}
                      tone={style.tone}
                      x={0}
                      y={0}
                      dark={dark}
                    />

                    {/* Clean Editorial Title & Colored Mono Subtitle */}
                    <text
                      y={44}
                      textAnchor="middle"
                      fill={dark ? '#ECECEC' : '#1E1B18'}
                      fontSize={12}
                      fontFamily="var(--font-inter), 'Inter', sans-serif"
                      fontWeight={600}
                      letterSpacing="-0.015em"
                    >
                      {node.label}
                    </text>

                    <text
                      y={59}
                      textAnchor="middle"
                      fill={sw.ink}
                      fontSize={9.2}
                      fontFamily="IBM Plex Mono, monospace"
                    >
                      {node.sublabel}
                    </text>
                  </g>
                );
              })}
            </g>
          </svg>

          {/* Compact Legend Bar at Bottom of Canvas */}
          <div className="absolute bottom-2.5 left-3 right-3 flex items-center justify-between gap-2 flex-wrap pointer-events-none">
            <div className="inline-flex items-center gap-2.5 px-3 py-1 rounded-full border border-[var(--hairline)] bg-[var(--surface)] mono text-[9.5px]">
              {(Object.keys(NODE_STYLE) as OntologyNodeType[]).map((t) => {
                const st = NODE_STYLE[t];
                const sw = swatches[st.tone];
                return (
                  <span
                    key={t}
                    className="inline-flex items-center gap-1"
                    style={{ color: sw.ink }}
                  >
                    <span
                      className="w-2 h-2 rounded-full"
                      style={{ background: sw.ink }}
                    />
                    <span>{st.badge}</span>
                  </span>
                );
              })}
            </div>

            <span className="mono text-[9.5px] text-[var(--muted)] px-2.5 py-1 rounded-full border border-[var(--hairline)] bg-[var(--surface)]">
              {source.toUpperCase()} &middot; Spark {sparkVersion} &middot; Drag
              any circle
            </span>
          </div>
        </div>
      </div>

      {/* RIGHT PANE (~34%): Docked Neo4j Node / Cypher / SHACL Inspector */}
      <div className="lg:col-span-4 min-h-0 flex flex-col bg-[var(--surface)] overflow-hidden">
        <div className="px-4 py-2 border-b border-[var(--hairline)] bg-[var(--bg)] flex items-center justify-between gap-2 shrink-0">
          <div className="inline-flex items-center p-0.5 rounded-[5px] border border-[var(--border)] bg-[var(--surface)]">
            <button
              type="button"
              onClick={() => setInspectorTab('node')}
              className={`mono text-[10px] uppercase tracking-[0.07em] px-2.5 py-1 rounded-[4px] cursor-pointer transition-colors ${
                inspectorTab === 'node'
                  ? 'bg-[var(--accent-soft)] text-[var(--accent)]'
                  : 'text-[var(--muted)] hover:text-[var(--ink)]'
              }`}
            >
              Node &amp; Cypher
            </button>
            <button
              type="button"
              onClick={() => setInspectorTab('shacl')}
              className={`mono text-[10px] uppercase tracking-[0.07em] px-2.5 py-1 rounded-[4px] cursor-pointer transition-colors ${
                inspectorTab === 'shacl'
                  ? 'bg-[var(--accent-soft)] text-[var(--accent)]'
                  : 'text-[var(--muted)] hover:text-[var(--ink)]'
              }`}
            >
              SHACL Rules ({conflicts.length + dependencies.length})
            </button>
          </div>
          <span className="mono text-[9.5px] text-[var(--accent)]">
            PySHACL 100%
          </span>
        </div>

        <div className="flex-1 min-h-0 overflow-y-auto p-5 space-y-4">
          {inspectorTab === 'node' && selectedNode ? (
            <div className="space-y-4" data-testid="neo4j-node-inspector">
              <div className="flex items-start gap-3">
                <span
                  className="w-10 h-10 rounded-full inline-flex items-center justify-center shrink-0"
                  style={{
                    background: selectedSwatch.halo,
                    border: `2px solid ${selectedSwatch.ink}`,
                    color: selectedSwatch.ink,
                  }}
                >
                  <SelectedIcon className="w-4 h-4" />
                </span>
                <div className="min-w-0 space-y-1">
                  <span
                    className="inline-block mono text-[9.5px] px-2 py-0.5 rounded-full"
                    style={{
                      background: selectedSwatch.halo,
                      color: selectedSwatch.ink,
                    }}
                  >
                    {selectedMeta?.badge}
                  </span>
                  <h3 className="text-[15px] font-medium text-[var(--ink)] leading-snug break-words">
                    {selectedNode.fullName}
                  </h3>
                </div>
              </div>

              <p className="text-[12.5px] text-[var(--body)] leading-relaxed">
                {selectedNode.description}
              </p>

              {/* Properties */}
              <div className="rounded-[6px] border border-[var(--border)] bg-[var(--bg)] divide-y divide-[var(--hairline)] mono text-[11px]">
                {Object.entries(selectedNode.properties).map(([k, v]) => (
                  <div
                    key={k}
                    className="px-3 py-2 flex items-center justify-between gap-2"
                  >
                    <span className="text-[var(--muted)]">{k}</span>
                    <span className="text-[var(--ink)] truncate">{v}</span>
                  </div>
                ))}
              </div>

              {/* Connected Hops */}
              {selectedRelations.outgoing.length > 0 && (
                <div className="space-y-1.5">
                  <div className="mono text-[9.5px] uppercase tracking-[0.1em] text-[var(--muted)] flex items-center gap-1">
                    <ArrowRight className="w-3 h-3 text-[var(--accent)]" />
                    <span>Outgoing Relationships</span>
                  </div>
                  <div className="space-y-1.5">
                    {selectedRelations.outgoing.map(({ edge, neighbor }) => {
                      if (!neighbor) return null;
                      const nMeta = NODE_STYLE[neighbor.nodeType];
                      const NIcon = nMeta.icon;
                      const nSw = swatches[nMeta.tone];
                      return (
                        <button
                          key={edge.id}
                          type="button"
                          onClick={() => setSelectedNodeId(neighbor.id)}
                          className="w-full p-2.5 rounded-[6px] border border-[var(--hairline)] bg-[var(--bg)] hover:border-[var(--border-strong)] flex items-center gap-2.5 text-left cursor-pointer transition-colors"
                        >
                          <span
                            className="w-7 h-7 rounded-full inline-flex items-center justify-center shrink-0"
                            style={{
                              background: nSw.halo,
                              border: `1.5px solid ${nSw.edge}`,
                              color: nSw.ink,
                            }}
                          >
                            <NIcon className="w-3.5 h-3.5" />
                          </span>
                          <div className="min-w-0 flex-1">
                            <div className="mono text-[9.5px] text-[var(--accent)]">
                              -[:{edge.relation}]-&gt;
                            </div>
                            <div className="mono text-[11.5px] text-[var(--ink)] truncate">
                              {neighbor.label}
                            </div>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {selectedRelations.incoming.length > 0 && (
                <div className="space-y-1.5">
                  <div className="mono text-[9.5px] uppercase tracking-[0.1em] text-[var(--muted)] flex items-center gap-1">
                    <ArrowLeft className="w-3 h-3 text-[var(--warn)]" />
                    <span>Incoming Relationships</span>
                  </div>
                  <div className="space-y-1.5">
                    {selectedRelations.incoming.map(({ edge, neighbor }) => {
                      if (!neighbor) return null;
                      const nMeta = NODE_STYLE[neighbor.nodeType];
                      const NIcon = nMeta.icon;
                      const nSw = swatches[nMeta.tone];
                      return (
                        <button
                          key={edge.id}
                          type="button"
                          onClick={() => setSelectedNodeId(neighbor.id)}
                          className="w-full p-2.5 rounded-[6px] border border-[var(--hairline)] bg-[var(--bg)] hover:border-[var(--border-strong)] flex items-center gap-2.5 text-left cursor-pointer transition-colors"
                        >
                          <span
                            className="w-7 h-7 rounded-full inline-flex items-center justify-center shrink-0"
                            style={{
                              background: nSw.halo,
                              border: `1.5px solid ${nSw.edge}`,
                              color: nSw.ink,
                            }}
                          >
                            <NIcon className="w-3.5 h-3.5" />
                          </span>
                          <div className="min-w-0 flex-1">
                            <div className="mono text-[9.5px] text-[var(--muted)]">
                              &lt;-[:{edge.relation}]-
                            </div>
                            <div className="mono text-[11.5px] text-[var(--ink)] truncate">
                              {neighbor.label}
                            </div>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* Read-Only Cypher Pattern */}
              {topic && (
                <div className="space-y-1.5 pt-1">
                  <div className="mono text-[9.5px] uppercase tracking-[0.1em] text-[var(--muted)]">
                    Read-Only Neo4j Cypher Traversal
                  </div>
                  <div className="p-3 rounded-[6px] border border-[var(--hairline)] bg-[var(--bg)] mono text-[10.5px] text-[var(--accent)] leading-relaxed break-words">
                    {topic.cypher}
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div className="space-y-4" data-testid="neo4j-shacl-inspector">
              <div className="space-y-1.5">
                <div className="mono text-[9.5px] uppercase tracking-[0.1em] text-[var(--muted)]">
                  Neo4j :Ontology_* Nodes
                </div>
                <div className="grid grid-cols-2 gap-1.5">
                  {Object.entries(stats).map(([lbl, count]) => (
                    <div
                      key={lbl}
                      className="px-2.5 py-2 rounded-[6px] border border-[var(--hairline)] bg-[var(--bg)] flex items-center justify-between gap-2"
                    >
                      <span className="mono text-[10px] text-[var(--muted)] truncate">
                        {lbl.replace('Ontology_', '')}
                      </span>
                      <span className="mono text-[12.5px] font-medium text-[var(--ink)]">
                        {count}
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              {/* Collapsible Conflict Guardrails Accordion */}
              <div className="rounded-[7px] border border-[var(--border)] bg-[var(--bg)] overflow-hidden">
                <button
                  type="button"
                  onClick={() => setConflictsOpen((prev) => !prev)}
                  aria-expanded={conflictsOpen}
                  data-testid="shacl-toggle-conflicts"
                  className="w-full px-3 py-2.5 flex items-center justify-between gap-2 bg-[var(--surface)] hover:bg-[var(--surface-2)] transition-colors cursor-pointer"
                >
                  <span className="mono text-[10px] uppercase tracking-[0.1em] text-[var(--warn)] flex items-center gap-1.5">
                    <ShieldAlert className="w-3.5 h-3.5" />
                    <span>Conflict Guardrails</span>
                  </span>
                  <span className="inline-flex items-center gap-1.5 mono text-[10px] text-[var(--muted)]">
                    <span className="px-1.5 py-0.5 rounded-[4px] bg-[var(--warn-soft)] text-[var(--warn)]">
                      {conflicts.length}
                    </span>
                    {conflictsOpen ? (
                      <ChevronDown className="w-3.5 h-3.5" />
                    ) : (
                      <ChevronRight className="w-3.5 h-3.5" />
                    )}
                  </span>
                </button>

                {conflictsOpen && (
                  <div className="p-2.5 space-y-1.5 border-t border-[var(--hairline)]">
                    {conflicts.map((c) => (
                      <div
                        key={c.id}
                        className="p-2.5 rounded-[6px] border border-[var(--hairline)] bg-[var(--surface)] space-y-1"
                      >
                        <div className="mono text-[11px] text-[var(--warn)] break-all">
                          {shortConfigKey(c.source)} &lt;-&gt;{' '}
                          {shortConfigKey(c.target)}
                        </div>
                        <div className="mono text-[10px] text-[var(--muted)]">
                          {c.conflict_type} &middot; {c.invariant}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Collapsible Dependency Rules Accordion */}
              <div className="rounded-[7px] border border-[var(--border)] bg-[var(--bg)] overflow-hidden">
                <button
                  type="button"
                  onClick={() => setDependenciesOpen((prev) => !prev)}
                  aria-expanded={dependenciesOpen}
                  data-testid="shacl-toggle-dependencies"
                  className="w-full px-3 py-2.5 flex items-center justify-between gap-2 bg-[var(--surface)] hover:bg-[var(--surface-2)] transition-colors cursor-pointer"
                >
                  <span className="mono text-[10px] uppercase tracking-[0.1em] text-[var(--accent)] flex items-center gap-1.5">
                    <ShieldCheck className="w-3.5 h-3.5" />
                    <span>Dependency Rules</span>
                  </span>
                  <span className="inline-flex items-center gap-1.5 mono text-[10px] text-[var(--muted)]">
                    <span className="px-1.5 py-0.5 rounded-[4px] bg-[var(--accent-soft)] text-[var(--accent)]">
                      {dependencies.length}
                    </span>
                    {dependenciesOpen ? (
                      <ChevronDown className="w-3.5 h-3.5" />
                    ) : (
                      <ChevronRight className="w-3.5 h-3.5" />
                    )}
                  </span>
                </button>

                {dependenciesOpen && (
                  <div className="p-2.5 space-y-1.5 border-t border-[var(--hairline)]">
                    {dependencies.map((d) => (
                      <div
                        key={d.id}
                        className="p-2.5 rounded-[6px] border border-[var(--hairline)] bg-[var(--surface)] space-y-1"
                      >
                        <div className="mono text-[11px] text-[var(--accent)] break-all">
                          {shortConfigKey(d.source)} -&gt;{' '}
                          {shortConfigKey(d.target)}
                        </div>
                        <div className="mono text-[10px] text-[var(--muted)]">
                          {d.condition}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
