"""Workload 06: Retail omnichannel cache pressure and shuffle (BN-10/03)."""

from __future__ import annotations

import time

from pyspark import StorageLevel
from pyspark.sql import SparkSession
from pyspark.sql import functions as F  # noqa: N812

from common import (
    build_spark_session,
    dataset_exists,
    emit_run_result,
    parse_job_args,
)

JOB_ID = "job-cache-pressure"


def ensure_data(spark: SparkSession, base_path: str) -> str:
    """Generate deterministic omnichannel inventory events Parquet dataset."""
    inv_path = f"{base_path}/inventory_events"
    if not dataset_exists(spark, inv_path):
        events = (
            spark.range(0, 400_000, numPartitions=8)
            .withColumn(
                "store_id",
                F.concat(
                    F.lit("STORE-"),
                    F.lpad((F.col("id") % 500).cast("string"), 4, "0"),
                ),
            )
            .withColumn(
                "sku_id",
                F.concat(
                    F.lit("SKU-"),
                    F.lpad((F.col("id") % 20_000).cast("string"), 6, "0"),
                ),
            )
            .withColumn("qty_delta", ((F.col("id") % 40) - 15).cast("int"))
            .withColumn(
                "unit_price",
                F.round((F.rand(seed=42) * 180.0) + 5.0, 2),
            )
            .withColumn(
                "warehouse_desc",
                F.concat(
                    F.lit("OMNICHANNEL_AISLE_META_"),
                    F.repeat(F.lit("STOCK_KEEPING_DESCRIPTION_"), 8),
                    F.col("id").cast("string"),
                ),
            )
        )
        events.write.mode("overwrite").parquet(inv_path)
    return inv_path


def main() -> None:
    """Execute store and SKU inventory aggregations with/without cache leaks."""
    args = parse_job_args(JOB_ID)
    spark = build_spark_session(
        f"optz-{JOB_ID}-{args.variant}",
        inject_canaries=args.inject_canaries,
    )
    app_id = spark.sparkContext.applicationId
    try:
        base_path = f"{args.data_root.rstrip('/')}/{JOB_ID}"
        inv_path = ensure_data(spark, base_path)

        started_at = time.monotonic()
        events = spark.read.parquet(inv_path)

        if args.variant == "patched":
            pruned = events.select(
                "store_id", "sku_id", "qty_delta", "unit_price"
            ).persist(StorageLevel.MEMORY_AND_DISK)
            store_cnt = (
                pruned.groupBy("store_id")
                .agg(F.sum("qty_delta").alias("net_qty"))
                .count()
            )
            sku_cnt = (
                pruned.groupBy("sku_id")
                .agg(
                    F.sum(F.col("qty_delta") * F.col("unit_price")).alias(
                        "inventory_value"
                    )
                )
                .count()
            )
            pruned.unpersist(blocking=False)
        else:
            cached = events.repartition(32, "store_id").persist(
                StorageLevel.MEMORY_ONLY
            )
            store_cnt = cached.count()
            sku_row = (
                cached.repartition(32, "sku_id")
                .groupBy("sku_id", "store_id")
                .agg(
                    F.sum(F.col("qty_delta") * F.col("unit_price")).alias(
                        "inventory_value"
                    ),
                    F.max("warehouse_desc").alias("sample_desc"),
                )
                .agg(
                    F.count("*").alias("sku_cnt"),
                    F.sum("inventory_value").alias("total_value"),
                )
                .collect()[0]
            )
            sku_cnt = int(sku_row["sku_cnt"])

        emit_run_result(
            JOB_ID,
            args.variant,
            app_id,
            started_at,
            {"store_cnt": store_cnt, "sku_cnt": sku_cnt},
        )
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
