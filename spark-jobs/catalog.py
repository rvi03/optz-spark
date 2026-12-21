"""Catalog of six runnable Spark 3.5 workloads with tuning config presets."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SparkJobSpec:
    """Specification for a curated runnable Apache Spark 3.5 workload."""

    job_id: str
    title: str
    domain: str
    script_name: str
    expected_rules: tuple[str, ...]
    expected_bottlenecks: tuple[str, ...]
    doc_anchors: tuple[str, ...]
    baseline_configs: dict[str, str]
    patched_configs: dict[str, str]


COMMON_SUBMIT_CONFIGS: dict[str, str] = {
    "spark.master": "spark://spark-master:7077",
    "spark.executor.instances": "2",
    "spark.executor.cores": "1",
    "spark.executor.memory": "768m",
    "spark.driver.memory": "512m",
    "spark.eventLog.enabled": "true",
    "spark.eventLog.compress": "true",
    "spark.eventLog.compression.codec": "zstd",
    "spark.eventLog.logBlockUpdates.enabled": "true",
    "spark.eventLog.dir": "s3a://optz-spark-logs/event-logs/",
    "spark.hadoop.fs.s3a.endpoint": "http://seaweedfs:8333",
    "spark.hadoop.fs.s3a.access.key": "optz_local_key",
    "spark.hadoop.fs.s3a.secret.key": "optz_local_secret",
    "spark.hadoop.fs.s3a.path.style.access": "true",
    "spark.hadoop.fs.s3a.connection.ssl.enabled": "false",
    "spark.hadoop.fs.s3a.impl": "org.apache.hadoop.fs.s3a.S3AFileSystem",
    "spark.hadoop.fs.s3a.fast.upload": "true",
    "spark.hadoop.fs.s3a.directory.marker.retention": "keep",
    "spark.hadoop.mapreduce.fileoutputcommitter.algorithm.version": "2",
    (
        "spark.hadoop.mapreduce.fileoutputcommitter.cleanup-failures.ignored"
    ): "true",
}


JOB_CATALOG: dict[str, SparkJobSpec] = {
    "job-skew-issue": SparkJobSpec(
        job_id="job-skew-issue",
        title="Data Skew Join",
        domain="E-commerce marketplace settlement",
        script_name="job_skew_issue.py",
        expected_rules=("DR-01",),
        expected_bottlenecks=("BN-01",),
        doc_anchors=("docs/sql-performance-tuning.md#optimizing-skew-join",),
        baseline_configs={
            "spark.sql.adaptive.enabled": "true",
            "spark.sql.adaptive.skewJoin.enabled": "false",
            "spark.sql.adaptive.coalescePartitions.enabled": "false",
            "spark.sql.autoBroadcastJoinThreshold": "-1",
            "spark.sql.shuffle.partitions": "32",
        },
        patched_configs={
            "spark.sql.adaptive.enabled": "true",
            "spark.sql.adaptive.skewJoin.enabled": "true",
            "spark.sql.adaptive.skewJoin.skewedPartitionFactor": "3",
            "spark.sql.adaptive.skewJoin.skewedPartitionThresholdInBytes": "4m",
            "spark.sql.adaptive.advisoryPartitionSizeInBytes": "2m",
            "spark.sql.adaptive.coalescePartitions.enabled": "true",
            "spark.sql.adaptive.forceOptimizeSkewedJoin": "true",
            "spark.sql.autoBroadcastJoinThreshold": "-1",
            "spark.sql.shuffle.partitions": "32",
        },
    ),
    "job-memory-spill": SparkJobSpec(
        job_id="job-memory-spill",
        title="Memory & Disk Spill",
        domain="Retail banking transaction risk",
        script_name="job_memory_spill.py",
        expected_rules=("DR-02", "DR-08"),
        expected_bottlenecks=("BN-02", "BN-05"),
        doc_anchors=(
            "docs/tuning.md#memory-management-overview",
            "docs/configuration.md#memory-management",
        ),
        baseline_configs={
            "spark.sql.adaptive.enabled": "false",
            "spark.sql.shuffle.partitions": "2",
            "spark.memory.fraction": "0.35",
            "spark.memory.storageFraction": "0.75",
            "spark.io.compression.codec": "lz4",
        },
        patched_configs={
            "spark.sql.adaptive.enabled": "true",
            "spark.sql.adaptive.coalescePartitions.enabled": "true",
            "spark.sql.adaptive.coalescePartitions.initialPartitionNum": "48",
            "spark.sql.adaptive.advisoryPartitionSizeInBytes": "16m",
            "spark.memory.fraction": "0.65",
            "spark.memory.storageFraction": "0.30",
            "spark.io.compression.codec": "zstd",
        },
    ),
    "job-missed-broadcast": SparkJobSpec(
        job_id="job-missed-broadcast",
        title="Missed Broadcast Join",
        domain="Global freight and logistics",
        script_name="job_missed_broadcast.py",
        expected_rules=("DR-06", "DR-03"),
        expected_bottlenecks=("BN-04", "BN-03"),
        doc_anchors=(
            "docs/sql-performance-tuning.md#converting-sort-merge-join-to-broadcast-join",
        ),
        baseline_configs={
            "spark.sql.adaptive.enabled": "true",
            "spark.sql.autoBroadcastJoinThreshold": "10485760",
            "spark.sql.shuffle.partitions": "64",
        },
        patched_configs={
            "spark.sql.adaptive.enabled": "true",
            "spark.sql.autoBroadcastJoinThreshold": "67108864",
            "spark.sql.adaptive.autoBroadcastJoinThreshold": "67108864",
            "spark.sql.adaptive.localShuffleReader.enabled": "true",
            "spark.sql.shuffle.partitions": "32",
        },
    ),
    "job-small-files": SparkJobSpec(
        job_id="job-small-files",
        title="Small Files & Partition Bloat",
        domain="Healthcare insurance claims",
        script_name="job_small_files.py",
        expected_rules=("DR-10", "DR-04"),
        expected_bottlenecks=("BN-06", "BN-03"),
        doc_anchors=(
            "docs/sql-performance-tuning.md#coalescing-post-shuffle-partitions",
            "docs/sql-data-sources-parquet.md",
        ),
        baseline_configs={
            "spark.sql.adaptive.enabled": "false",
            "spark.sql.files.maxPartitionBytes": "131072",
            "spark.sql.files.openCostInBytes": "0",
            "spark.sql.shuffle.partitions": "200",
        },
        patched_configs={
            "spark.sql.adaptive.enabled": "true",
            "spark.sql.adaptive.coalescePartitions.enabled": "true",
            "spark.sql.adaptive.coalescePartitions.parallelismFirst": "false",
            "spark.sql.adaptive.advisoryPartitionSizeInBytes": "33554432",
            "spark.sql.files.maxPartitionBytes": "134217728",
            "spark.sql.files.openCostInBytes": "4194304",
            "spark.sql.shuffle.partitions": "32",
        },
    ),
    "job-python-udf": SparkJobSpec(
        job_id="job-python-udf",
        title="Slow Python UDF",
        domain="Travel booking dynamic pricing",
        script_name="job_python_udf.py",
        expected_rules=("DR-12",),
        expected_bottlenecks=("BN-09",),
        doc_anchors=(
            "docs/sql-pyspark-pandas-with-arrow.md#arrow-python-udfs",
        ),
        baseline_configs={
            "spark.sql.execution.pythonUDF.arrow.enabled": "false",
            "spark.sql.execution.arrow.pyspark.enabled": "false",
            "spark.serializer": "org.apache.spark.serializer.JavaSerializer",
            "spark.sql.shuffle.partitions": "16",
        },
        patched_configs={
            "spark.sql.execution.pythonUDF.arrow.enabled": "true",
            "spark.sql.execution.arrow.pyspark.enabled": "true",
            "spark.sql.execution.arrow.maxRecordsPerBatch": "10000",
            "spark.serializer": "org.apache.spark.serializer.KryoSerializer",
            "spark.sql.shuffle.partitions": "16",
        },
    ),
    "job-cache-pressure": SparkJobSpec(
        job_id="job-cache-pressure",
        title="Cache Pressure & Shuffle",
        domain="Retail omnichannel inventory",
        script_name="job_cache_pressure.py",
        expected_rules=("DR-13", "DR-03"),
        expected_bottlenecks=("BN-10", "BN-03"),
        doc_anchors=(
            "docs/tuning.md#memory-management-overview",
            "docs/sql-performance-tuning.md#caching-data-in-memory",
        ),
        baseline_configs={
            "spark.sql.adaptive.enabled": "true",
            "spark.memory.storageFraction": "0.70",
            "spark.serializer": "org.apache.spark.serializer.JavaSerializer",
            "spark.sql.shuffle.partitions": "32",
        },
        patched_configs={
            "spark.sql.adaptive.enabled": "true",
            "spark.memory.storageFraction": "0.35",
            "spark.serializer": "org.apache.spark.serializer.KryoSerializer",
            "spark.sql.adaptive.coalescePartitions.enabled": "true",
            "spark.sql.shuffle.partitions": "32",
        },
    ),
}
