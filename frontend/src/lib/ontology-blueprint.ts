import type {
  ArchitectureOntologyResponse,
  OntologyGraphEdge,
  OntologyGraphNode,
} from './types';

export const DEFAULT_ONTOLOGY_NODES: OntologyGraphNode[] = [
  // :Symptom nodes
  {
    id: 'sym:dr01_skew',
    label: 'DR-01',
    full_name: 'Data Skew & Straggler Tasks',
    node_type: 'Symptom',
    description:
      'High max/p50 task duration and shuffle-read skew inside a single stage.',
    properties: { rule_id: 'DR-01', severity: 'CRITICAL' },
  },
  {
    id: 'sym:dr02_spill',
    label: 'DR-02',
    full_name: 'Execution Memory & Disk Spill',
    node_type: 'Symptom',
    description:
      'UnsafeExternalSorter spills memory buffers to local disk during sort or aggregate.',
    properties: { rule_id: 'DR-02', severity: 'CRITICAL' },
  },
  {
    id: 'sym:dr06_missed_broadcast',
    label: 'DR-06',
    full_name: 'Missed Broadcast Join',
    node_type: 'Symptom',
    description:
      'SortMergeJoin ran despite a small build-side relation well under 100 MiB.',
    properties: { rule_id: 'DR-06', severity: 'HIGH' },
  },
  {
    id: 'sym:dr10_small_files',
    label: 'DR-10',
    full_name: 'Small Files & Partition Bloat',
    node_type: 'Symptom',
    description:
      'Excess tiny Parquet scan tasks spend wall time in driver scheduler delay.',
    properties: { rule_id: 'DR-10', severity: 'HIGH' },
  },
  {
    id: 'sym:dr12_python_udf',
    label: 'DR-12',
    full_name: 'Row-by-Row Python UDF',
    node_type: 'Symptom',
    description:
      'BatchEvalPython serializes pickled rows across socket IPC with Arrow disabled.',
    properties: { rule_id: 'DR-12', severity: 'HIGH' },
  },
  {
    id: 'sym:dr13_cache',
    label: 'DR-13',
    full_name: 'Cache Storage Starvation',
    node_type: 'Symptom',
    description:
      'Unpersisted MEMORY_ONLY RDD blocks pin unified RAM and starve execution.',
    properties: { rule_id: 'DR-13', severity: 'HIGH' },
  },
  // :RootCause nodes
  {
    id: 'rc:bn01_skew',
    label: 'BN-01',
    full_name: 'Hot Key Partition Skew',
    node_type: 'RootCause',
    description:
      'Hash partitioning routes hot keys and NULLs to one reducer while AQE skew split is off.',
    properties: { bottleneck_family: 'BN-01', spark_version: '3.5.x' },
  },
  {
    id: 'rc:bn02_spill',
    label: 'BN-02',
    full_name: 'Execution Pool Exhaustion',
    node_type: 'RootCause',
    description:
      'Undersized shuffle partitions or high storageFraction exhaust Tungsten execution memory.',
    properties: { bottleneck_family: 'BN-02', spark_version: '3.5.x' },
  },
  {
    id: 'rc:bn04_broadcast',
    label: 'BN-04',
    full_name: 'Suboptimal Broadcast Cap',
    node_type: 'RootCause',
    description:
      'Small dimension tables exceed 10m default threshold causing full sort-merge shuffle.',
    properties: { bottleneck_family: 'BN-04', spark_version: '3.5.x' },
  },
  {
    id: 'rc:bn06_small_files',
    label: 'BN-06',
    full_name: 'Uncompacted Input Files',
    node_type: 'RootCause',
    description:
      'Low maxPartitionBytes and zero openCostInBytes spawn excessive tiny scan tasks.',
    properties: { bottleneck_family: 'BN-06', spark_version: '3.5.x' },
  },
  {
    id: 'rc:bn09_python_udf',
    label: 'BN-09',
    full_name: 'Pickled Python UDF IPC',
    node_type: 'RootCause',
    description:
      'JVM threads stall waiting on pickled row IPC because Arrow Python UDF defaults false.',
    properties: { bottleneck_family: 'BN-09', spark_version: '3.5.x' },
  },
  {
    id: 'rc:bn10_cache',
    label: 'BN-10',
    full_name: 'MEMORY_ONLY Cache Leak',
    node_type: 'RootCause',
    description:
      'Retained deserialized blocks up to storageFraction cannot be evicted by shuffles.',
    properties: { bottleneck_family: 'BN-10', spark_version: '3.5.x' },
  },
  // :Action nodes
  {
    id: 'act:enable_aqe_skew_join',
    label: 'AQE Skew Split',
    full_name: 'Enable and Calibrate AQE Skew Join',
    node_type: 'Action',
    description:
      'Enable AQE skewJoin and calibrate skewedPartitionThresholdInBytes above advisory size.',
    properties: { action_type: 'HYBRID', priority: '1' },
  },
  {
    id: 'act:tune_execution_spill',
    label: 'Rebalance RAM',
    full_name: 'Increase Parallelism & Rebalance Unified Memory',
    node_type: 'Action',
    description:
      'Raise shuffle parallelism with AQE coalescing and lower storageFraction to free execution RAM.',
    properties: { action_type: 'HYBRID', priority: '1' },
  },
  {
    id: 'act:enable_broadcast_join',
    label: 'Broadcast Hash',
    full_name: 'Raise Broadcast Threshold & Prune Columns',
    node_type: 'Action',
    description:
      'Tune static and adaptive autoBroadcastJoinThreshold consistently under driver heap budget.',
    properties: { action_type: 'HYBRID', priority: '1' },
  },
  {
    id: 'act:compact_small_files',
    label: 'Bin-Pack Files',
    full_name: 'Bin-Pack Small Input Files & Coalesce',
    node_type: 'Action',
    description:
      'Restore 128 MB maxPartitionBytes and 4 MB openCostInBytes with AQE post-shuffle coalescing.',
    properties: { action_type: 'HYBRID', priority: '1' },
  },
  {
    id: 'act:eliminate_python_udf',
    label: 'Arrow UDF',
    full_name: 'Enable Arrow Python UDFs or Native SQL',
    node_type: 'Action',
    description:
      'Enable Spark 3.5 Arrow vectorized Python UDF batching and KryoSerializer.',
    properties: { action_type: 'HYBRID', priority: '1' },
  },
  {
    id: 'act:fix_cache_lifecycle',
    label: 'Serialized Cache',
    full_name: 'Use Serialized Storage & Unpersist',
    node_type: 'Action',
    description:
      'Switch from MEMORY_ONLY to MEMORY_AND_DISK_SER, lower storageFraction, and unpersist.',
    properties: { action_type: 'HYBRID', priority: '1' },
  },
  // :SparkConfig hubs
  {
    id: 'cfg:spark.sql.adaptive.enabled',
    label: 'aqe.enabled',
    full_name: 'spark.sql.adaptive.enabled',
    node_type: 'SparkConfig',
    description:
      'Master Adaptive Query Execution switch required by skewJoin, coalescing, and local shuffle reader.',
    properties: { default: 'true', scope: 'RUNTIME' },
  },
  {
    id: 'cfg:spark.sql.adaptive.skewJoin.enabled',
    label: 'skewJoin.enabled',
    full_name: 'spark.sql.adaptive.skewJoin.enabled',
    node_type: 'SparkConfig',
    description:
      'Dynamically splits skewed sort-merge join partitions at runtime.',
    properties: { default: 'true', scope: 'RUNTIME' },
  },
  {
    id: 'cfg:spark.sql.adaptive.coalescePartitions.enabled',
    label: 'coalesce.enabled',
    full_name: 'spark.sql.adaptive.coalescePartitions.enabled',
    node_type: 'SparkConfig',
    description:
      'Merges contiguous small post-shuffle partitions up to advisory size.',
    properties: { default: 'true', scope: 'RUNTIME' },
  },
  {
    id: 'cfg:spark.memory.storageFraction',
    label: 'storageFraction',
    full_name: 'spark.memory.storageFraction',
    node_type: 'SparkConfig',
    description:
      'Protected storage pool share inside unified memory; >= 0.70 starves shuffles.',
    properties: { default: '0.5', scope: 'STATIC' },
  },
  {
    id: 'cfg:spark.sql.autoBroadcastJoinThreshold',
    label: 'autoBroadcast',
    full_name: 'spark.sql.autoBroadcastJoinThreshold',
    node_type: 'SparkConfig',
    description:
      'Maximum table byte size broadcast to workers (hard Spark cap is 8 GB).',
    properties: { default: '10m', scope: 'RUNTIME' },
  },
  {
    id: 'cfg:spark.sql.files.maxPartitionBytes',
    label: 'maxPartBytes',
    full_name: 'spark.sql.files.maxPartitionBytes',
    node_type: 'SparkConfig',
    description: 'Target bytes packed into each file-scan input partition.',
    properties: { default: '128m', scope: 'RUNTIME' },
  },
  {
    id: 'cfg:spark.sql.execution.pythonUDF.arrow.enabled',
    label: 'pythonUDF.arrow',
    full_name: 'spark.sql.execution.pythonUDF.arrow.enabled',
    node_type: 'SparkConfig',
    description:
      'Enables Spark 3.5 Apache Arrow vectorized batching for standard Python UDFs.',
    properties: { default: 'false', scope: 'RUNTIME' },
  },
  {
    id: 'cfg:spark.serializer',
    label: 'serializer',
    full_name: 'spark.serializer',
    node_type: 'SparkConfig',
    description:
      'KryoSerializer shrinks serialized cache and shuffle footprint vs JavaSerializer.',
    properties: { default: 'JavaSerializer', scope: 'STATIC' },
  },
  // :Tradeoff nodes
  {
    id: 'trd:skew_replication',
    label: 'Side Replication',
    full_name: 'Opposite-Side Partition Replication',
    node_type: 'Tradeoff',
    description:
      'Keep skewedPartitionThresholdInBytes strictly above advisoryPartitionSizeInBytes.',
    properties: { risk_level: 'MEDIUM', resource: 'network_shuffle_read' },
  },
  {
    id: 'trd:broadcast_driver_oom',
    label: 'Driver Heap OOM',
    full_name: 'Driver Heap Expansion On Broadcast',
    node_type: 'Tradeoff',
    description:
      'Keep broadcast threshold under 10% of driver heap and always under 8 GB cap.',
    properties: { risk_level: 'HIGH', resource: 'driver_heap' },
  },
  {
    id: 'trd:arrow_type_coercion',
    label: 'Arrow Coercion',
    full_name: 'Strict Arrow Type Coercion',
    node_type: 'Tradeoff',
    description:
      'Validate edge-case nulls and numeric casts in staging or rewrite in SQL.',
    properties: { risk_level: 'MEDIUM', resource: 'udf_correctness' },
  },
];

export const DEFAULT_ONTOLOGY_EDGES: OntologyGraphEdge[] = [
  // Symptom -> RootCause
  {
    id: 'e-dr01-bn01',
    source: 'sym:dr01_skew',
    target: 'rc:bn01_skew',
    relation: 'INDICATES',
  },
  {
    id: 'e-dr02-bn02',
    source: 'sym:dr02_spill',
    target: 'rc:bn02_spill',
    relation: 'INDICATES',
  },
  {
    id: 'e-dr06-bn04',
    source: 'sym:dr06_missed_broadcast',
    target: 'rc:bn04_broadcast',
    relation: 'INDICATES',
  },
  {
    id: 'e-dr10-bn06',
    source: 'sym:dr10_small_files',
    target: 'rc:bn06_small_files',
    relation: 'INDICATES',
  },
  {
    id: 'e-dr12-bn09',
    source: 'sym:dr12_python_udf',
    target: 'rc:bn09_python_udf',
    relation: 'INDICATES',
  },
  {
    id: 'e-dr13-bn10',
    source: 'sym:dr13_cache',
    target: 'rc:bn10_cache',
    relation: 'INDICATES',
  },
  // RootCause -> Action
  {
    id: 'e-bn01-act',
    source: 'rc:bn01_skew',
    target: 'act:enable_aqe_skew_join',
    relation: 'RESOLVED_BY',
  },
  {
    id: 'e-bn02-act',
    source: 'rc:bn02_spill',
    target: 'act:tune_execution_spill',
    relation: 'RESOLVED_BY',
  },
  {
    id: 'e-bn04-act',
    source: 'rc:bn04_broadcast',
    target: 'act:enable_broadcast_join',
    relation: 'RESOLVED_BY',
  },
  {
    id: 'e-bn06-act',
    source: 'rc:bn06_small_files',
    target: 'act:compact_small_files',
    relation: 'RESOLVED_BY',
  },
  {
    id: 'e-bn09-act',
    source: 'rc:bn09_python_udf',
    target: 'act:eliminate_python_udf',
    relation: 'RESOLVED_BY',
  },
  {
    id: 'e-bn10-act',
    source: 'rc:bn10_cache',
    target: 'act:fix_cache_lifecycle',
    relation: 'RESOLVED_BY',
  },
  // Action -> SparkConfig
  {
    id: 'e-skew-aqe',
    source: 'act:enable_aqe_skew_join',
    target: 'cfg:spark.sql.adaptive.enabled',
    relation: 'TUNES',
  },
  {
    id: 'e-skew-cfg',
    source: 'act:enable_aqe_skew_join',
    target: 'cfg:spark.sql.adaptive.skewJoin.enabled',
    relation: 'TUNES',
  },
  {
    id: 'e-spill-coal',
    source: 'act:tune_execution_spill',
    target: 'cfg:spark.sql.adaptive.coalescePartitions.enabled',
    relation: 'TUNES',
  },
  {
    id: 'e-spill-sf',
    source: 'act:tune_execution_spill',
    target: 'cfg:spark.memory.storageFraction',
    relation: 'TUNES',
  },
  {
    id: 'e-bhj-cfg',
    source: 'act:enable_broadcast_join',
    target: 'cfg:spark.sql.autoBroadcastJoinThreshold',
    relation: 'TUNES',
  },
  {
    id: 'e-files-cfg',
    source: 'act:compact_small_files',
    target: 'cfg:spark.sql.files.maxPartitionBytes',
    relation: 'TUNES',
  },
  {
    id: 'e-files-coal',
    source: 'act:compact_small_files',
    target: 'cfg:spark.sql.adaptive.coalescePartitions.enabled',
    relation: 'TUNES',
  },
  {
    id: 'e-udf-arrow',
    source: 'act:eliminate_python_udf',
    target: 'cfg:spark.sql.execution.pythonUDF.arrow.enabled',
    relation: 'TUNES',
  },
  {
    id: 'e-udf-ser',
    source: 'act:eliminate_python_udf',
    target: 'cfg:spark.serializer',
    relation: 'TUNES',
  },
  {
    id: 'e-cache-sf',
    source: 'act:fix_cache_lifecycle',
    target: 'cfg:spark.memory.storageFraction',
    relation: 'TUNES',
  },
  {
    id: 'e-cache-ser',
    source: 'act:fix_cache_lifecycle',
    target: 'cfg:spark.serializer',
    relation: 'TUNES',
  },
  // Action -> Tradeoff
  {
    id: 'e-skew-trd',
    source: 'act:enable_aqe_skew_join',
    target: 'trd:skew_replication',
    relation: 'INCURS',
  },
  {
    id: 'e-bhj-trd',
    source: 'act:enable_broadcast_join',
    target: 'trd:broadcast_driver_oom',
    relation: 'INCURS',
  },
  {
    id: 'e-udf-trd',
    source: 'act:eliminate_python_udf',
    target: 'trd:arrow_type_coercion',
    relation: 'INCURS',
  },
  // Config -> Config Neo4j dependencies
  {
    id: 'e-dep-skew-aqe',
    source: 'cfg:spark.sql.adaptive.skewJoin.enabled',
    target: 'cfg:spark.sql.adaptive.enabled',
    relation: 'DEPENDS_ON',
  },
  {
    id: 'e-dep-coal-aqe',
    source: 'cfg:spark.sql.adaptive.coalescePartitions.enabled',
    target: 'cfg:spark.sql.adaptive.enabled',
    relation: 'DEPENDS_ON',
  },
];

export const DEFAULT_ONTOLOGY_SNAPSHOT: ArchitectureOntologyResponse = {
  source: 'neo4j',
  spark_version: '3.5',
  read_only: true,
  stats: {
    Ontology_SparkConfig: 66,
    Ontology_DocSection: 26,
    Ontology_Symptom: 14,
    Ontology_RootCause: 10,
    Ontology_OptimizationAction: 13,
    Ontology_ConfigDependencyRule: 16,
    Ontology_ConfigConflictRule: 15,
  },
  root_causes: [],
  conflicts: [
    {
      id: 'cnf:01',
      source: 'spark.executor.heartbeatInterval',
      target: 'spark.network.timeout',
      relation: 'CONFLICTS_WITH',
      conflict_type: 'HARD_ERROR',
      invariant: 'heartbeatInterval < network.timeout',
      resolution:
        'Keep network.timeout at least 3x larger than heartbeatInterval.',
    },
    {
      id: 'cnf:02',
      source: 'spark.sql.adaptive.skewJoin.skewedPartitionThresholdInBytes',
      target: 'spark.sql.adaptive.advisoryPartitionSizeInBytes',
      relation: 'CONFLICTS_WITH',
      conflict_type: 'PERF_REGRESSION',
      invariant:
        'skewedPartitionThresholdInBytes > advisoryPartitionSizeInBytes',
      resolution: 'Raise skewedPartitionThresholdInBytes above advisory size.',
    },
    {
      id: 'cnf:04',
      source: 'spark.sql.autoBroadcastJoinThreshold',
      target: 'spark.sql.adaptive.autoBroadcastJoinThreshold',
      relation: 'CONFLICTS_WITH',
      conflict_type: 'RUNTIME_FAILURE',
      invariant: 'autoBroadcastJoinThreshold <= 8g',
      resolution: 'Keep broadcast threshold at or below 256m.',
    },
    {
      id: 'cnf:08',
      source: 'spark.dynamicAllocation.enabled',
      target: 'spark.shuffle.service.enabled',
      relation: 'CONFLICTS_WITH',
      conflict_type: 'RUNTIME_FAILURE',
      invariant:
        'shuffleTracking.enabled == true OR shuffle.service.enabled == true',
      resolution:
        'Enable shuffleTracking or external shuffle service with DRA.',
    },
    {
      id: 'cnf:09',
      source: 'spark.kryoserializer.buffer.max',
      target: 'spark.serializer',
      relation: 'CONFLICTS_WITH',
      conflict_type: 'HARD_ERROR',
      invariant: 'kryoserializer.buffer.max < 2048m',
      resolution: 'Keep kryoserializer.buffer.max at or below 2047m.',
    },
    {
      id: 'cnf:12',
      source: 'spark.memory.storageFraction',
      target: 'spark.memory.fraction',
      relation: 'CONFLICTS_WITH',
      conflict_type: 'PERF_REGRESSION',
      invariant: 'memory.storageFraction <= 0.5',
      resolution: 'Lower storageFraction to 0.30-0.50 for shuffle-heavy jobs.',
    },
  ],
  dependencies: [
    {
      id: 'dep:01',
      source: 'spark.sql.adaptive.coalescePartitions.enabled',
      target: 'spark.sql.adaptive.enabled',
      relation: 'DEPENDS_ON',
      condition: 'spark.sql.adaptive.enabled == true',
    },
    {
      id: 'dep:05',
      source: 'spark.sql.adaptive.skewJoin.enabled',
      target: 'spark.sql.adaptive.enabled',
      relation: 'DEPENDS_ON',
      condition: 'spark.sql.adaptive.enabled == true',
    },
    {
      id: 'dep:06',
      source: 'spark.sql.adaptive.skewJoin.skewedPartitionFactor',
      target: 'spark.sql.adaptive.skewJoin.enabled',
      relation: 'DEPENDS_ON',
      condition: 'spark.sql.adaptive.skewJoin.enabled == true',
    },
    {
      id: 'dep:07',
      source: 'spark.sql.adaptive.skewJoin.skewedPartitionThresholdInBytes',
      target: 'spark.sql.adaptive.skewJoin.enabled',
      relation: 'DEPENDS_ON',
      condition: 'spark.sql.adaptive.skewJoin.enabled == true',
    },
    {
      id: 'dep:12',
      source: 'spark.memory.offHeap.size',
      target: 'spark.memory.offHeap.enabled',
      relation: 'DEPENDS_ON',
      condition: 'spark.memory.offHeap.enabled == true',
    },
    {
      id: 'dep:14',
      source: 'spark.dynamicAllocation.enabled',
      target: 'spark.dynamicAllocation.shuffleTracking.enabled',
      relation: 'DEPENDS_ON',
      condition: 'shuffleTracking.enabled == true',
    },
    {
      id: 'dep:15',
      source: 'spark.sql.execution.pythonUDF.arrow.enabled',
      target: 'spark.sql.execution.arrow.pyspark.enabled',
      relation: 'DEPENDS_ON',
      condition: 'pyarrow installed across cluster',
    },
  ],
  graph_nodes: DEFAULT_ONTOLOGY_NODES,
  graph_edges: DEFAULT_ONTOLOGY_EDGES,
};
