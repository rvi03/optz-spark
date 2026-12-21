"""Shared PySpark 3.5 session builder, S3A setup, and canary helpers."""

from __future__ import annotations

import argparse
import json
import os
import time
from typing import Any

from pyspark.sql import SparkSession

CANARY_AWS_KEY = "AKIAIOSFODNN7EXAMPLE"
CANARY_JDBC_URI = (
    "jdbc:postgresql://audit_user:super_secret_pw_99@internal-db:5432/ledger"
)
CANARY_EMAIL = "canary.auditor@example.com"


def parse_job_args(job_id: str) -> argparse.Namespace:
    """Parse common CLI arguments for Spark 3.5 benchmark jobs.

    Args:
        job_id: Canonical workload identifier.

    Returns:
        Parsed argparse Namespace.
    """
    parser = argparse.ArgumentParser(description=f"Run Spark 3.5 job {job_id}")
    parser.add_argument(
        "--variant",
        choices=("baseline", "patched"),
        default="baseline",
        help="Execution variant selecting baseline or patched logic.",
    )
    parser.add_argument(
        "--data-root",
        default="s3a://optz-spark-data",
        help="Root URI for synthetic Parquet datasets.",
    )
    parser.add_argument(
        "--inject-canaries",
        action="store_true",
        default=True,
        help="Embed non-real PII and secret canaries to verify scrubbing.",
    )
    return parser.parse_args()


def build_spark_session(
    app_name: str,
    inject_canaries: bool = True,
) -> SparkSession:
    """Build a SparkSession configured for S3A parity against SeaweedFS.

    Args:
        app_name: Spark application name.
        inject_canaries: Whether to embed controlled PII/secret test canaries.

    Returns:
        Active SparkSession.
    """
    s3_endpoint = os.environ.get("SPARK_S3_ENDPOINT", "http://seaweedfs:8333")
    s3_access = os.environ.get("S3_ACCESS_KEY_ID", "optz_local_key")
    s3_secret = os.environ.get("S3_SECRET_ACCESS_KEY", "optz_local_secret")

    builder = (
        SparkSession.builder.appName(app_name)
        .config("spark.hadoop.fs.s3a.endpoint", s3_endpoint)
        .config("spark.hadoop.fs.s3a.access.key", s3_access)
        .config("spark.hadoop.fs.s3a.secret.key", s3_secret)
        .config("spark.hadoop.fs.s3a.path.style.access", "true")
        .config(
            "spark.hadoop.fs.s3a.impl",
            "org.apache.hadoop.fs.s3a.S3AFileSystem",
        )
        .config("spark.hadoop.fs.s3a.connection.ssl.enabled", "false")
        .config("spark.ui.showConsoleProgress", "false")
    )
    if inject_canaries:
        builder = (
            builder.config("spark.optz.canary.secret.token", CANARY_AWS_KEY)
            .config("spark.optz.canary.jdbc.url", CANARY_JDBC_URI)
            .config("spark.optz.canary.owner", CANARY_EMAIL)
        )
    spark = builder.getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    return spark


def dataset_exists(spark: SparkSession, path: str) -> bool:
    """Return True if a Parquet dataset directory contains a _SUCCESS marker.

    Args:
        spark: Active SparkSession.
        path: Hadoop-compatible dataset path.

    Returns:
        True when ``<path>/_SUCCESS`` exists.
    """
    jvm = spark._jvm
    hconf = spark._jsc.hadoopConfiguration()
    target = jvm.org.apache.hadoop.fs.Path(f"{path.rstrip('/')}/_SUCCESS")
    fs = target.getFileSystem(hconf)
    return bool(fs.exists(target))


def emit_run_result(
    job_id: str,
    variant: str,
    app_id: str,
    started_at: float,
    extra: dict[str, Any] | None = None,
) -> None:
    """Emit a single machine-readable JSON summary line for the job runner.

    Args:
        job_id: Workload identifier.
        variant: ``baseline`` or ``patched``.
        app_id: Assigned Spark application ID.
        started_at: Monotonic timestamp captured before execution.
        extra: Optional metrics dictionary.
    """
    payload: dict[str, Any] = {
        "optz_job_result": True,
        "job_id": job_id,
        "variant": variant,
        "app_id": app_id,
        "elapsed_sec": round(time.monotonic() - started_at, 2),
    }
    if extra:
        payload.update(extra)
    print(json.dumps(payload), flush=True)
