"""Grounded Spark 3.5 rule-to-patch templates and safety invariants."""

from __future__ import annotations

from dataclasses import dataclass

from optz_spark.contracts import (
    BottleneckFamily,
    ConfigChange,
    ConfigScope,
    TradeoffNotice,
)


@dataclass(frozen=True)
class RulePatchTemplate:
    """Verified Spark 3.5 patch blueprint mapped to a detection rule."""

    rule_id: str
    bottleneck_id: BottleneckFamily
    configs: tuple[ConfigChange, ...]
    code_rewrites: tuple[str, ...]
    tradeoffs: tuple[TradeoffNotice, ...]
    doc_anchors: tuple[str, ...]
    speedup_min: float
    speedup_max: float


RULE_PATCH_TEMPLATES: dict[str, RulePatchTemplate] = {
    "DR-01": RulePatchTemplate(
        rule_id="DR-01",
        bottleneck_id=BottleneckFamily.BN_01,
        configs=(
            ConfigChange(
                config_key="spark.sql.adaptive.enabled",
                recommended_value="true",
                scope=ConfigScope.RUNTIME,
                rationale=(
                    "Enable Adaptive Query Execution (AQE) required for "
                    "runtime skew join splitting."
                ),
                doc_anchor=(
                    "docs/sql-performance-tuning.md#adaptive-query-execution"
                ),
            ),
            ConfigChange(
                config_key="spark.sql.adaptive.skewJoin.enabled",
                recommended_value="true",
                scope=ConfigScope.RUNTIME,
                rationale=(
                    "Split skewed SortMergeJoin partitions dynamically into "
                    "balanced sub-tasks."
                ),
                doc_anchor="docs/sql-performance-tuning.md#optimizing-skew-join",
            ),
            ConfigChange(
                config_key="spark.sql.adaptive.skewJoin.skewedPartitionFactor",
                recommended_value="3",
                scope=ConfigScope.RUNTIME,
                rationale=(
                    "Detect skewed partitions exceeding 3x median shuffle "
                    "partition size."
                ),
                doc_anchor="docs/sql-performance-tuning.md#optimizing-skew-join",
            ),
            ConfigChange(
                config_key=(
                    "spark.sql.adaptive.skewJoin."
                    "skewedPartitionThresholdInBytes"
                ),
                recommended_value="4m",
                scope=ConfigScope.RUNTIME,
                rationale=(
                    "Lower skew threshold above advisoryPartitionSizeInBytes "
                    "so skew splitting activates on mid-sized partitions."
                ),
                doc_anchor="docs/sql-performance-tuning.md#optimizing-skew-join",
            ),
            ConfigChange(
                config_key="spark.sql.adaptive.advisoryPartitionSizeInBytes",
                recommended_value="2m",
                scope=ConfigScope.RUNTIME,
                rationale=(
                    "Set target split partition size strictly below "
                    "skewedPartitionThresholdInBytes."
                ),
                doc_anchor="docs/sql-performance-tuning.md#optimizing-skew-join",
            ),
            ConfigChange(
                config_key="spark.sql.adaptive.forceOptimizeSkewedJoin",
                recommended_value="true",
                scope=ConfigScope.RUNTIME,
                rationale=(
                    "Allow AQE skew optimization even when extra shuffle "
                    "exchange is needed."
                ),
                doc_anchor="docs/sql-performance-tuning.md#optimizing-skew-join",
            ),
        ),
        code_rewrites=(
            (
                "Isolate NULL join keys before SortMergeJoin and union "
                "non-matching NULL rows after the join."
            ),
        ),
        tradeoffs=(
            TradeoffNotice(
                risk_level="LOW",
                impacted_resource="Shuffle read I/O",
                mitigation_note=(
                    "Duplicating matching build-side partitions increases "
                    "small-side shuffle reads slightly while eliminating "
                    "straggler wall time."
                ),
            ),
        ),
        doc_anchors=("docs/sql-performance-tuning.md#optimizing-skew-join",),
        speedup_min=2.0,
        speedup_max=4.5,
    ),
    "DR-02": RulePatchTemplate(
        rule_id="DR-02",
        bottleneck_id=BottleneckFamily.BN_02,
        configs=(
            ConfigChange(
                config_key="spark.sql.adaptive.enabled",
                recommended_value="true",
                scope=ConfigScope.RUNTIME,
                rationale=(
                    "Enable AQE to size shuffle partitions dynamically and "
                    "prevent oversized per-task buffers."
                ),
                doc_anchor=(
                    "docs/sql-performance-tuning.md#adaptive-query-execution"
                ),
            ),
            ConfigChange(
                config_key="spark.sql.adaptive.coalescePartitions.enabled",
                recommended_value="true",
                scope=ConfigScope.RUNTIME,
                rationale="Enable AQE post-shuffle partition coalescing.",
                doc_anchor=(
                    "docs/sql-performance-tuning.md#"
                    "coalescing-post-shuffle-partitions"
                ),
            ),
            ConfigChange(
                config_key=(
                    "spark.sql.adaptive.coalescePartitions.initialPartitionNum"
                ),
                recommended_value="48",
                scope=ConfigScope.RUNTIME,
                rationale=(
                    "Increase initial shuffle partition count to shrink "
                    "per-task sort and hash-aggregate memory footprint."
                ),
                doc_anchor=(
                    "docs/sql-performance-tuning.md#"
                    "coalescing-post-shuffle-partitions"
                ),
            ),
            ConfigChange(
                config_key="spark.memory.fraction",
                recommended_value="0.65",
                scope=ConfigScope.STATIC,
                rationale=(
                    "Expand unified execution/storage memory pool to reduce "
                    "disk spill."
                ),
                doc_anchor="docs/configuration.md#memory-management",
            ),
            ConfigChange(
                config_key="spark.memory.storageFraction",
                recommended_value="0.30",
                scope=ConfigScope.STATIC,
                rationale=(
                    "Reduce protected storage reservation so execution "
                    "operators retain more heap before spilling."
                ),
                doc_anchor="docs/tuning.md#memory-management-overview",
            ),
            ConfigChange(
                config_key="spark.io.compression.codec",
                recommended_value="zstd",
                scope=ConfigScope.STATIC,
                rationale=(
                    "Use zstd compression to shrink shuffle and spill "
                    "disk volume."
                ),
                doc_anchor="docs/configuration.md#compression-and-serialization",
            ),
        ),
        code_rewrites=(
            (
                "Prune unused wide columns before Window/groupBy and replace "
                "unbounded collect_list() with scalar aggregates."
            ),
        ),
        tradeoffs=(
            TradeoffNotice(
                risk_level="LOW",
                impacted_resource="CPU & storage cache eviction",
                mitigation_note=(
                    "Lowering storageFraction allows cached blocks to evict "
                    "earlier in favor of spill-free execution."
                ),
            ),
        ),
        doc_anchors=(
            "docs/tuning.md#memory-management-overview",
            "docs/configuration.md#memory-management",
        ),
        speedup_min=2.0,
        speedup_max=3.5,
    ),
    "DR-03": RulePatchTemplate(
        rule_id="DR-03",
        bottleneck_id=BottleneckFamily.BN_03,
        configs=(
            ConfigChange(
                config_key="spark.sql.adaptive.enabled",
                recommended_value="true",
                scope=ConfigScope.RUNTIME,
                rationale="Enable AQE to optimize post-shuffle exchanges.",
                doc_anchor=(
                    "docs/sql-performance-tuning.md#adaptive-query-execution"
                ),
            ),
            ConfigChange(
                config_key="spark.sql.adaptive.coalescePartitions.enabled",
                recommended_value="true",
                scope=ConfigScope.RUNTIME,
                rationale="Coalesce redundant small post-shuffle partitions.",
                doc_anchor=(
                    "docs/sql-performance-tuning.md#"
                    "coalescing-post-shuffle-partitions"
                ),
            ),
        ),
        code_rewrites=(
            (
                "Remove redundant repartition() calls and project only "
                "required columns before shuffle exchanges."
            ),
        ),
        tradeoffs=(
            TradeoffNotice(
                risk_level="LOW",
                impacted_resource="Output partition count",
                mitigation_note=(
                    "Verify downstream file parallelism after removing "
                    "intermediate repartition stages."
                ),
            ),
        ),
        doc_anchors=(
            "docs/sql-performance-tuning.md#coalescing-post-shuffle-partitions",
        ),
        speedup_min=1.5,
        speedup_max=2.8,
    ),
    "DR-04": RulePatchTemplate(
        rule_id="DR-04",
        bottleneck_id=BottleneckFamily.BN_03,
        configs=(
            ConfigChange(
                config_key="spark.sql.adaptive.enabled",
                recommended_value="true",
                scope=ConfigScope.RUNTIME,
                rationale="Enable AQE to collapse tiny shuffle partitions.",
                doc_anchor=(
                    "docs/sql-performance-tuning.md#adaptive-query-execution"
                ),
            ),
            ConfigChange(
                config_key="spark.sql.adaptive.coalescePartitions.enabled",
                recommended_value="true",
                scope=ConfigScope.RUNTIME,
                rationale=(
                    "Coalesce small post-shuffle partitions to eliminate "
                    "scheduler delay."
                ),
                doc_anchor=(
                    "docs/sql-performance-tuning.md#"
                    "coalescing-post-shuffle-partitions"
                ),
            ),
            ConfigChange(
                config_key=(
                    "spark.sql.adaptive.coalescePartitions.minPartitionSize"
                ),
                recommended_value="4m",
                scope=ConfigScope.RUNTIME,
                rationale=(
                    "Use canonical Spark 3.5 minPartitionSize instead of "
                    "deprecated minPartitionNum."
                ),
                doc_anchor=(
                    "docs/sql-performance-tuning.md#"
                    "coalescing-post-shuffle-partitions"
                ),
            ),
            ConfigChange(
                config_key=(
                    "spark.sql.adaptive.coalescePartitions.parallelismFirst"
                ),
                recommended_value="false",
                scope=ConfigScope.RUNTIME,
                rationale=(
                    "Prioritize target advisory partition size over cluster "
                    "parallelism to collapse tiny shuffle tasks."
                ),
                doc_anchor=(
                    "docs/sql-performance-tuning.md#"
                    "coalescing-post-shuffle-partitions"
                ),
            ),
            ConfigChange(
                config_key="spark.sql.adaptive.advisoryPartitionSizeInBytes",
                recommended_value="33554432",
                scope=ConfigScope.RUNTIME,
                rationale=(
                    "Target 32 MiB post-shuffle partitions for balanced tasks."
                ),
                doc_anchor=(
                    "docs/sql-performance-tuning.md#"
                    "coalescing-post-shuffle-partitions"
                ),
            ),
        ),
        code_rewrites=(
            "Use df.rebalance() for compacted output writes instead of small "
            "fixed shuffle partitions.",
        ),
        tradeoffs=(
            TradeoffNotice(
                risk_level="LOW",
                impacted_resource="Stage parallelism",
                mitigation_note=(
                    "Setting parallelismFirst=false can reduce task count "
                    "below core count on very small datasets."
                ),
            ),
        ),
        doc_anchors=(
            "docs/sql-performance-tuning.md#coalescing-post-shuffle-partitions",
        ),
        speedup_min=2.0,
        speedup_max=4.5,
    ),
    "DR-06": RulePatchTemplate(
        rule_id="DR-06",
        bottleneck_id=BottleneckFamily.BN_04,
        configs=(
            ConfigChange(
                config_key="spark.sql.adaptive.enabled",
                recommended_value="true",
                scope=ConfigScope.RUNTIME,
                rationale=(
                    "Allow AQE to dynamically convert SortMergeJoin to "
                    "BroadcastHashJoin after runtime size estimation."
                ),
                doc_anchor=(
                    "docs/sql-performance-tuning.md#"
                    "converting-sort-merge-join-to-broadcast-join"
                ),
            ),
            ConfigChange(
                config_key="spark.sql.autoBroadcastJoinThreshold",
                recommended_value="67108864",
                scope=ConfigScope.RUNTIME,
                rationale=(
                    "Raise static broadcast join threshold to 64 MiB (well "
                    "below the 8 GiB hard limit) to broadcast compact lookup "
                    "tables."
                ),
                doc_anchor=(
                    "docs/sql-performance-tuning.md#"
                    "converting-sort-merge-join-to-broadcast-join"
                ),
            ),
            ConfigChange(
                config_key="spark.sql.adaptive.autoBroadcastJoinThreshold",
                recommended_value="67108864",
                scope=ConfigScope.RUNTIME,
                rationale=(
                    "Align AQE broadcast threshold with static threshold to "
                    "prevent silent override."
                ),
                doc_anchor=(
                    "docs/sql-performance-tuning.md#"
                    "converting-sort-merge-join-to-broadcast-join"
                ),
            ),
            ConfigChange(
                config_key="spark.sql.adaptive.localShuffleReader.enabled",
                recommended_value="true",
                scope=ConfigScope.RUNTIME,
                rationale=(
                    "Avoid network shuffle reads on the probe side after "
                    "converting to BroadcastHashJoin."
                ),
                doc_anchor=(
                    "docs/sql-performance-tuning.md#"
                    "converting-sort-merge-join-to-broadcast-join"
                ),
            ),
        ),
        code_rewrites=(
            "Project only required dimension columns before joining so the "
            "broadcast build table stays compact.",
        ),
        tradeoffs=(
            TradeoffNotice(
                risk_level="MEDIUM",
                impacted_resource="Driver & executor heap",
                mitigation_note=(
                    "Keep autoBroadcastJoinThreshold <= 256m and verify "
                    "driver.memory accommodates the broadcast table."
                ),
            ),
        ),
        doc_anchors=(
            "docs/sql-performance-tuning.md#"
            "converting-sort-merge-join-to-broadcast-join",
        ),
        speedup_min=2.0,
        speedup_max=3.2,
    ),
    "DR-08": RulePatchTemplate(
        rule_id="DR-08",
        bottleneck_id=BottleneckFamily.BN_05,
        configs=(
            ConfigChange(
                config_key="spark.memory.storageFraction",
                recommended_value="0.30",
                scope=ConfigScope.STATIC,
                rationale=(
                    "Free JVM old-generation heap for execution buffers to "
                    "lower GC pause overhead."
                ),
                doc_anchor="docs/tuning.md#memory-management-overview",
            ),
            ConfigChange(
                config_key="spark.serializer",
                recommended_value="org.apache.spark.serializer.KryoSerializer",
                scope=ConfigScope.STATIC,
                rationale=(
                    "Use Kryo serialization for smaller in-memory object "
                    "footprint and reduced GC pressure."
                ),
                doc_anchor="docs/tuning.md#data-serialization",
            ),
        ),
        code_rewrites=(
            "Avoid wide object allocations inside aggregations and prefer "
            "compact Catalyst primitive types.",
        ),
        tradeoffs=(
            TradeoffNotice(
                risk_level="LOW",
                impacted_resource="Executor CPU",
                mitigation_note=(
                    "Kryo reduces heap pressure with minimal serialization CPU "
                    "overhead."
                ),
            ),
        ),
        doc_anchors=("docs/tuning.md#memory-management-overview",),
        speedup_min=1.4,
        speedup_max=2.5,
    ),
    "DR-10": RulePatchTemplate(
        rule_id="DR-10",
        bottleneck_id=BottleneckFamily.BN_06,
        configs=(
            ConfigChange(
                config_key="spark.sql.files.maxPartitionBytes",
                recommended_value="134217728",
                scope=ConfigScope.RUNTIME,
                rationale=(
                    "Pack small Parquet files up to 128 MiB per scan task to "
                    "eliminate task scheduling overhead."
                ),
                doc_anchor="docs/sql-data-sources-parquet.md",
            ),
            ConfigChange(
                config_key="spark.sql.files.openCostInBytes",
                recommended_value="4194304",
                scope=ConfigScope.RUNTIME,
                rationale=(
                    "Account for 4 MiB file-open cost when bin-packing small "
                    "input files into scan partitions."
                ),
                doc_anchor="docs/sql-data-sources-parquet.md",
            ),
        ),
        code_rewrites=(
            "Compact upstream micro-batch Parquet output with df.rebalance() "
            "before downstream scans.",
        ),
        tradeoffs=(
            TradeoffNotice(
                risk_level="LOW",
                impacted_resource="Scan task parallelism",
                mitigation_note=(
                    "Ensure maxPartitionBytes leaves enough scan tasks to "
                    "saturate available executor cores."
                ),
            ),
        ),
        doc_anchors=("docs/sql-data-sources-parquet.md",),
        speedup_min=2.2,
        speedup_max=5.0,
    ),
    "DR-12": RulePatchTemplate(
        rule_id="DR-12",
        bottleneck_id=BottleneckFamily.BN_09,
        configs=(
            ConfigChange(
                config_key="spark.sql.execution.pythonUDF.arrow.enabled",
                recommended_value="true",
                scope=ConfigScope.RUNTIME,
                rationale=(
                    "Enable Spark 3.5 Arrow-optimized Python UDFs to replace "
                    "row-by-row pickle BatchEvalPython execution."
                ),
                doc_anchor=(
                    "docs/sql-pyspark-pandas-with-arrow.md#arrow-python-udfs"
                ),
            ),
            ConfigChange(
                config_key="spark.sql.execution.arrow.pyspark.enabled",
                recommended_value="true",
                scope=ConfigScope.RUNTIME,
                rationale=(
                    "Enable columnar Arrow transfer between JVM and Python "
                    "workers (replaces deprecated arrow.enabled)."
                ),
                doc_anchor=(
                    "docs/sql-pyspark-pandas-with-arrow.md#arrow-python-udfs"
                ),
            ),
            ConfigChange(
                config_key="spark.sql.execution.arrow.maxRecordsPerBatch",
                recommended_value="10000",
                scope=ConfigScope.RUNTIME,
                rationale=(
                    "Bound Arrow batch size for predictable Python worker "
                    "memory usage."
                ),
                doc_anchor=(
                    "docs/sql-pyspark-pandas-with-arrow.md#arrow-python-udfs"
                ),
            ),
            ConfigChange(
                config_key="spark.serializer",
                recommended_value="org.apache.spark.serializer.KryoSerializer",
                scope=ConfigScope.STATIC,
                rationale="Eliminate JavaSerializer overhead across stages.",
                doc_anchor="docs/tuning.md#data-serialization",
            ),
        ),
        code_rewrites=(
            (
                "Replace row-by-row @udf with native Catalyst expressions "
                "(F.when / arithmetic) or @udf(useArrow=True)."
            ),
        ),
        tradeoffs=(
            TradeoffNotice(
                risk_level="LOW",
                impacted_resource="Python worker memory",
                mitigation_note=(
                    "Keep arrow.maxRecordsPerBatch <= 10000 on memory-"
                    "constrained executors."
                ),
            ),
        ),
        doc_anchors=(
            "docs/sql-pyspark-pandas-with-arrow.md#arrow-python-udfs",
        ),
        speedup_min=3.0,
        speedup_max=8.0,
    ),
    "DR-13": RulePatchTemplate(
        rule_id="DR-13",
        bottleneck_id=BottleneckFamily.BN_10,
        configs=(
            ConfigChange(
                config_key="spark.memory.storageFraction",
                recommended_value="0.35",
                scope=ConfigScope.STATIC,
                rationale=(
                    "Shrink protected storage fraction so cached RDDs do not "
                    "starve execution operators."
                ),
                doc_anchor="docs/tuning.md#memory-management-overview",
            ),
            ConfigChange(
                config_key="spark.serializer",
                recommended_value="org.apache.spark.serializer.KryoSerializer",
                scope=ConfigScope.STATIC,
                rationale=(
                    "Use Kryo serialization with serialized storage levels "
                    "to cut cache RAM footprint."
                ),
                doc_anchor="docs/tuning.md#memory-management-overview",
            ),
            ConfigChange(
                config_key="spark.sql.adaptive.coalescePartitions.enabled",
                recommended_value="true",
                scope=ConfigScope.RUNTIME,
                rationale="Coalesce downstream shuffle partitions via AQE.",
                doc_anchor=(
                    "docs/sql-performance-tuning.md#"
                    "coalescing-post-shuffle-partitions"
                ),
            ),
        ),
        code_rewrites=(
            (
                "Switch from MEMORY_ONLY to StorageLevel.MEMORY_AND_DISK "
                "(serialized in PySpark 3.5) or drop single-use caches and "
                "call df.unpersist() immediately after reuse."
            ),
        ),
        tradeoffs=(
            TradeoffNotice(
                risk_level="LOW",
                impacted_resource="CPU deserialization",
                mitigation_note=(
                    "MEMORY_AND_DISK_SER trades minor Kryo CPU time for "
                    "significantly lower JVM heap pressure."
                ),
            ),
        ),
        doc_anchors=(
            "docs/tuning.md#memory-management-overview",
            "docs/sql-performance-tuning.md#caching-data-in-memory",
        ),
        speedup_min=1.8,
        speedup_max=3.0,
    ),
}


def rule_to_telemetry_tool(rule_id: str) -> str:
    """Map a Spark 3.5 detection rule ID to its primary telemetry MCP tool.

    Args:
        rule_id: Detection rule identifier such as ``DR-01``.

    Returns:
        Canonical ``telemetry-mcp`` tool name.
    """
    mapping = {
        "DR-01": "telemetry_get_stage_skew",
        "DR-02": "telemetry_get_spill_stages",
        "DR-03": "telemetry_get_sql_plans",
        "DR-04": "telemetry_get_scan_tasks",
        "DR-05": "telemetry_get_stage_skew",
        "DR-06": "telemetry_get_sql_plans",
        "DR-07": "telemetry_get_failures",
        "DR-08": "telemetry_get_spill_stages",
        "DR-09": "telemetry_get_failures",
        "DR-10": "telemetry_get_scan_tasks",
        "DR-11": "telemetry_get_failures",
        "DR-12": "telemetry_get_sql_plans",
        "DR-13": "telemetry_get_storage_blocks",
        "DR-14": "telemetry_get_stage_timeline",
    }
    return mapping.get(rule_id, "telemetry_get_stage_skew")
