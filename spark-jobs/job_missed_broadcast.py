"""Workload 03: Global shipment-to-carrier missed broadcast join (BN-04/03)."""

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

JOB_ID = "job-missed-broadcast"


def ensure_data(spark: SparkSession, base_path: str) -> tuple[str, str]:
    """Generate deterministic shipments and ~16 MB carrier_routes datasets."""
    shipments_path = f"{base_path}/shipments_v2"
    routes_path = f"{base_path}/carrier_routes_v2"

    if not dataset_exists(spark, shipments_path):
        shipments = (
            spark.range(0, 600_000, numPartitions=8)
            .withColumn(
                "carrier_route_id",
                F.concat(
                    F.lit("RT-"),
                    F.lpad((F.col("id") % 80_000).cast("string"), 6, "0"),
                ),
            )
            .withColumn(
                "weight_kg",
                F.round((F.rand(seed=42) * 150.0) + 1.0, 2),
            )
            .withColumn(
                "origin_port",
                F.concat(F.lit("PORT-"), (F.col("id") % 40).cast("string")),
            )
            .withColumn(
                "customs_payload",
                F.concat_ws(
                    "-",
                    F.sha2(F.col("id").cast("string"), 256),
                    F.sha2((F.col("id") + 7).cast("string"), 256),
                ),
            )
        )
        shipments.write.mode("overwrite").parquet(shipments_path)

    if not dataset_exists(spark, routes_path):
        routes = (
            spark.range(0, 80_000, numPartitions=4)
            .withColumn(
                "carrier_route_id",
                F.concat(
                    F.lit("RT-"), F.lpad(F.col("id").cast("string"), 6, "0")
                ),
            )
            .withColumn(
                "carrier_name",
                F.concat(F.lit("CARRIER-"), (F.col("id") % 25).cast("string")),
            )
            .withColumn(
                "rate_per_kg",
                F.round((F.col("id") % 15) * 0.45 + 1.25, 2),
            )
            .withColumn(
                "route_policy_notes",
                F.concat_ws(
                    "-",
                    F.sha2(F.col("id").cast("string"), 512),
                    F.sha2((F.col("id") + 31).cast("string"), 512),
                    F.sha2((F.col("id") + 97).cast("string"), 512),
                ),
            )
            .drop("id")
        )
        routes.write.mode("overwrite").parquet(routes_path)

    return shipments_path, routes_path


def main() -> None:
    """Execute shipment-to-carrier routing join."""
    args = parse_job_args(JOB_ID)
    spark = build_spark_session(
        f"optz-{JOB_ID}-{args.variant}",
        inject_canaries=args.inject_canaries,
    )
    app_id = spark.sparkContext.applicationId
    try:
        base_path = f"{args.data_root.rstrip('/')}/{JOB_ID}"
        shipments_path, routes_path = ensure_data(spark, base_path)

        started_at = time.monotonic()
        shipments = spark.read.parquet(shipments_path)
        routes = spark.read.parquet(routes_path)

        if args.variant == "patched":
            routes_pruned = routes.select(
                "carrier_route_id", "carrier_name", "rate_per_kg"
            )
            joined = shipments.join(
                F.broadcast(routes_pruned), on="carrier_route_id", how="inner"
            )
        else:
            joined = shipments.join(routes, on="carrier_route_id", how="inner")

        agg = joined.groupBy("carrier_name").agg(
            F.sum(F.col("weight_kg") * F.col("rate_per_kg")).alias(
                "freight_cost"
            ),
            F.count("*").alias("shipment_count"),
        )
        row = agg.agg(
            F.count("*").alias("carriers"),
            F.sum("freight_cost").alias("total_freight"),
        ).collect()[0]
        emit_run_result(
            JOB_ID,
            args.variant,
            app_id,
            started_at,
            {
                "carriers": int(row["carriers"]),
                "total_freight": float(row["total_freight"] or 0.0),
            },
        )
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
