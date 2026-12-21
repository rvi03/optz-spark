"""Workload 02: Retail banking risk ledger and spill aggregation (BN-02/05)."""

from __future__ import annotations

import time

from pyspark.sql import SparkSession, Window
from pyspark.sql import functions as F  # noqa: N812

from common import (
    build_spark_session,
    dataset_exists,
    emit_run_result,
    parse_job_args,
)

JOB_ID = "job-memory-spill"


def ensure_data(spark: SparkSession, base_path: str) -> str:
    """Generate deterministic wide banking transactions Parquet dataset."""
    txns_path = f"{base_path}/transactions_v2"
    if not dataset_exists(spark, txns_path):
        txns = (
            spark.range(0, 600_000, numPartitions=8)
            .withColumn(
                "account_id",
                F.concat(
                    F.lit("ACCT-"),
                    F.lpad((F.col("id") % 40_000).cast("string"), 6, "0"),
                ),
            )
            .withColumn(
                "branch_code",
                F.concat(F.lit("BR-"), (F.col("id") % 250).cast("string")),
            )
            .withColumn(
                "txn_ts",
                F.lit(1_735_689_600) + (F.col("id") % 2_592_000),
            )
            .withColumn(
                "amount",
                F.round((F.rand(seed=42) * 2000.0) - 800.0, 2),
            )
            .withColumn(
                "audit_note",
                F.concat_ws(
                    "-",
                    F.sha2(F.col("id").cast("string"), 512),
                    F.sha2((F.col("id") + 17).cast("string"), 512),
                ),
            )
        )
        txns.write.mode("overwrite").parquet(txns_path)
    return txns_path


def main() -> None:
    """Execute rolling account ledger window and branch risk aggregation."""
    args = parse_job_args(JOB_ID)
    spark = build_spark_session(
        f"optz-{JOB_ID}-{args.variant}",
        inject_canaries=args.inject_canaries,
    )
    app_id = spark.sparkContext.applicationId
    try:
        base_path = f"{args.data_root.rstrip('/')}/{JOB_ID}"
        txns_path = ensure_data(spark, base_path)

        started_at = time.monotonic()
        txns = spark.read.parquet(txns_path)

        if args.variant == "patched":
            pruned = txns.select(
                "account_id", "branch_code", "txn_ts", "amount"
            )
            win = Window.partitionBy("account_id").orderBy("txn_ts")
            rolled = pruned.withColumn(
                "running_balance", F.sum("amount").over(win)
            )
            summary = rolled.groupBy("account_id", "branch_code").agg(
                F.count("*").alias("txn_count"),
                F.max("running_balance").alias("peak_balance"),
                F.sum("amount").alias("net_amount"),
            )
        else:
            win = Window.partitionBy("account_id").orderBy("txn_ts")
            rolled = txns.withColumn(
                "running_balance", F.sum("amount").over(win)
            )
            summary = rolled.groupBy("account_id", "branch_code").agg(
                F.collect_list("audit_note").alias("audit_trail"),
                F.max("running_balance").alias("peak_balance"),
            )

        if args.variant == "patched":
            row = summary.agg(
                F.count("*").alias("out_rows"),
                F.sum("net_amount").alias("net_total"),
            ).collect()[0]
        else:
            row = summary.agg(
                F.count("*").alias("out_rows"),
                F.sum(F.size("audit_trail")).alias("audit_items"),
                F.max("peak_balance").alias("max_peak"),
            ).collect()[0]
        emit_run_result(
            JOB_ID,
            args.variant,
            app_id,
            started_at,
            {"out_rows": int(row["out_rows"])},
        )
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
