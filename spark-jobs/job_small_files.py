"""Workload 04: Healthcare claims small files and tiny shuffle (BN-06/03)."""

from __future__ import annotations

import time

from pyspark.sql import SparkSession
from pyspark.sql import functions as F  # noqa: N812

from common import (
    build_spark_session,
    dataset_exists,
    emit_run_result,
    parse_job_args,
)

JOB_ID = "job-small-files"


def ensure_data(spark: SparkSession, base_path: str) -> str:
    """Generate 240 tiny Parquet files simulating uncompacted micro-batches."""
    claims_path = f"{base_path}/claims_raw"
    if not dataset_exists(spark, claims_path):
        claims = (
            spark.range(0, 240_000, numPartitions=240)
            .withColumn(
                "provider_id",
                F.concat(
                    F.lit("PROV-"),
                    F.lpad((F.col("id") % 5000).cast("string"), 5, "0"),
                ),
            )
            .withColumn(
                "claim_date",
                F.concat(
                    F.lit("2026-11-"),
                    F.lpad(((F.col("id") % 28) + 1).cast("string"), 2, "0"),
                ),
            )
            .withColumn(
                "claim_status",
                F.when(F.col("id") % 10 == 0, F.lit("DENIED")).otherwise(
                    F.lit("APPROVED")
                ),
            )
            .withColumn(
                "billed_amount",
                F.round((F.rand(seed=42) * 1800.0) + 45.0, 2),
            )
            .withColumn(
                "diagnosis_note",
                F.concat(F.lit("ICD10_CLAIM_"), F.col("id").cast("string")),
            )
        )
        claims.write.mode("overwrite").parquet(claims_path)
    return claims_path


def main() -> None:
    """Scan uncompacted claims files and aggregate provider totals."""
    args = parse_job_args(JOB_ID)
    spark = build_spark_session(
        f"optz-{JOB_ID}-{args.variant}",
        inject_canaries=args.inject_canaries,
    )
    app_id = spark.sparkContext.applicationId
    try:
        base_path = f"{args.data_root.rstrip('/')}/{JOB_ID}"
        claims_path = ensure_data(spark, base_path)

        started_at = time.monotonic()
        claims = spark.read.parquet(claims_path)
        valid = claims.filter(F.col("claim_status") == "APPROVED")
        rollup = valid.groupBy("provider_id", "claim_date").agg(
            F.sum("billed_amount").alias("approved_total"),
            F.count("*").alias("claim_count"),
        )
        if args.variant == "patched":
            rollup = rollup.coalesce(4)

        provider_days = rollup.count()
        emit_run_result(
            JOB_ID,
            args.variant,
            app_id,
            started_at,
            {"provider_days": provider_days},
        )
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
