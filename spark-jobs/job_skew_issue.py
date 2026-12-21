"""Workload 01: E-commerce order-to-merchant settlement join (BN-01)."""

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

JOB_ID = "job-skew-issue"


def ensure_data(spark: SparkSession, base_path: str) -> tuple[str, str]:
    """Generate deterministic skewed orders and merchants Parquet datasets."""
    orders_path = f"{base_path}/orders"
    merchants_path = f"{base_path}/merchants"

    if not dataset_exists(spark, orders_path):
        orders = (
            spark.range(0, 600_000, numPartitions=8)
            .withColumn(
                "merchant_id",
                F.when(F.col("id") % 10 < 5, F.lit("M-0001"))
                .when(F.col("id") % 10 < 7, F.lit(None).cast("string"))
                .otherwise(
                    F.concat(
                        F.lit("M-"),
                        F.lpad(
                            ((F.col("id") % 49_999) + 2).cast("string"), 5, "0"
                        ),
                    )
                ),
            )
            .withColumn(
                "order_amount",
                F.round((F.rand(seed=42) * 450.0) + 15.0, 2),
            )
            .withColumn(
                "payload_json",
                F.concat(
                    F.lit('{"channel":"web","currency":"USD","note":"'),
                    F.repeat(F.lit("settlement_meta_"), 6),
                    F.col("id").cast("string"),
                    F.lit('"}'),
                ),
            )
        )
        orders.write.mode("overwrite").parquet(orders_path)

    if not dataset_exists(spark, merchants_path):
        merchants = (
            spark.range(1, 50_001, numPartitions=4)
            .withColumn(
                "merchant_id",
                F.concat(
                    F.lit("M-"), F.lpad(F.col("id").cast("string"), 5, "0")
                ),
            )
            .withColumn(
                "settlement_tier",
                F.when(F.col("id") % 3 == 0, F.lit("ENTERPRISE"))
                .when(F.col("id") % 3 == 1, F.lit("GROWTH"))
                .otherwise(F.lit("STANDARD")),
            )
            .withColumn(
                "tax_rate",
                F.round((F.col("id") % 12) * 0.01 + 0.05, 3),
            )
            .drop("id")
        )
        merchants.write.mode("overwrite").parquet(merchants_path)

    return orders_path, merchants_path


def main() -> None:
    """Execute the skewed order-to-merchant settlement join."""
    args = parse_job_args(JOB_ID)
    spark = build_spark_session(
        f"optz-{JOB_ID}-{args.variant}",
        inject_canaries=args.inject_canaries,
    )
    app_id = spark.sparkContext.applicationId
    try:
        base_path = f"{args.data_root.rstrip('/')}/{JOB_ID}"
        orders_path, merchants_path = ensure_data(spark, base_path)

        started_at = time.monotonic()
        orders = spark.read.parquet(orders_path)
        merchants = spark.read.parquet(merchants_path)

        if args.variant == "patched":
            # Pre-aggregate per merchant_id before the join so map-side partial
            # aggregation collapses skewed M-0001 and NULL keys before shuffle.
            pre_agg = (
                orders.withColumn("payload_hash", F.sha2("payload_json", 256))
                .groupBy("merchant_id")
                .agg(
                    F.sum("order_amount").alias("total_settlement"),
                    F.count("*").alias("order_count"),
                    F.max("payload_hash").alias("last_hash"),
                )
            )
            result = pre_agg.join(
                merchants.select("merchant_id", "settlement_tier"),
                on="merchant_id",
                how="left",
            ).withColumn(
                "settlement_tier",
                F.coalesce(F.col("settlement_tier"), F.lit("UNASSIGNED")),
            )
        else:
            joined = orders.join(merchants, on="merchant_id", how="left")
            result = (
                joined.withColumn("payload_hash", F.sha2("payload_json", 256))
                .groupBy("merchant_id", "settlement_tier")
                .agg(
                    F.sum("order_amount").alias("total_settlement"),
                    F.count("*").alias("order_count"),
                    F.max("payload_hash").alias("last_hash"),
                )
            )
        summary = result.agg(
            F.count("*").alias("groups"),
            F.sum("total_settlement").alias("grand_total"),
            F.max("last_hash").alias("sample_hash"),
        ).collect()[0]
        emit_run_result(
            JOB_ID,
            args.variant,
            app_id,
            started_at,
            {
                "summary_rows": int(summary["groups"]),
                "grand_total": float(summary["grand_total"] or 0.0),
            },
        )
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
