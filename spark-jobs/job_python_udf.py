"""Workload 05: Travel booking dynamic fare Python UDF scoring (BN-09)."""

from __future__ import annotations

import time

from pyspark.sql import SparkSession
from pyspark.sql import functions as F  # noqa: N812
from pyspark.sql.types import DoubleType

from common import (
    build_spark_session,
    dataset_exists,
    emit_run_result,
    parse_job_args,
)

JOB_ID = "job-python-udf"


def _score_fare_py(
    base_fare: float,
    distance_km: int,
    loyalty_tier: str,
    season_code: str,
    advance_days: int,
) -> float:
    """Compute dynamic itinerary fare in pure Python for row-by-row UDF."""
    mult = 1.0
    if season_code == "PEAK":
        mult *= 1.35
    elif season_code == "SHOULDER":
        mult *= 1.12
    else:
        mult *= 0.92

    if advance_days < 7:
        mult *= 1.28
    elif advance_days > 45:
        mult *= 0.88

    if loyalty_tier == "PLATINUM":
        mult *= 0.85
    elif loyalty_tier == "GOLD":
        mult *= 0.92

    distance_surcharge = 0.04 * float(distance_km)
    return round((float(base_fare) * mult) + distance_surcharge, 2)


def ensure_data(spark: SparkSession, base_path: str) -> str:
    """Generate deterministic airline and hotel booking Parquet dataset."""
    bookings_path = f"{base_path}/bookings"
    if not dataset_exists(spark, bookings_path):
        bookings = (
            spark.range(0, 300_000, numPartitions=8)
            .withColumn(
                "base_fare",
                F.round((F.rand(seed=42) * 900.0) + 75.0, 2),
            )
            .withColumn("distance_km", ((F.col("id") % 4500) + 250).cast("int"))
            .withColumn(
                "loyalty_tier",
                F.when(F.col("id") % 5 == 0, F.lit("PLATINUM"))
                .when(F.col("id") % 5 <= 2, F.lit("GOLD"))
                .otherwise(F.lit("STANDARD")),
            )
            .withColumn(
                "season_code",
                F.when(F.col("id") % 3 == 0, F.lit("PEAK"))
                .when(F.col("id") % 3 == 1, F.lit("SHOULDER"))
                .otherwise(F.lit("OFF_PEAK")),
            )
            .withColumn("advance_days", (F.col("id") % 90).cast("int"))
        )
        bookings.write.mode("overwrite").parquet(bookings_path)
    return bookings_path


def main() -> None:
    """Score fares via row-by-row Python UDF or native Catalyst SQL."""
    args = parse_job_args(JOB_ID)
    spark = build_spark_session(
        f"optz-{JOB_ID}-{args.variant}",
        inject_canaries=args.inject_canaries,
    )
    app_id = spark.sparkContext.applicationId
    try:
        base_path = f"{args.data_root.rstrip('/')}/{JOB_ID}"
        bookings_path = ensure_data(spark, base_path)

        started_at = time.monotonic()
        bookings = spark.read.parquet(bookings_path)

        if args.variant == "patched":
            season_m = (
                F.when(F.col("season_code") == "PEAK", F.lit(1.35))
                .when(F.col("season_code") == "SHOULDER", F.lit(1.12))
                .otherwise(F.lit(0.92))
            )
            adv_m = (
                F.when(F.col("advance_days") < 7, F.lit(1.28))
                .when(F.col("advance_days") > 45, F.lit(0.88))
                .otherwise(F.lit(1.0))
            )
            tier_m = (
                F.when(F.col("loyalty_tier") == "PLATINUM", F.lit(0.85))
                .when(F.col("loyalty_tier") == "GOLD", F.lit(0.92))
                .otherwise(F.lit(1.0))
            )
            scored = bookings.withColumn(
                "final_fare",
                F.round(
                    (F.col("base_fare") * season_m * adv_m * tier_m)
                    + (F.col("distance_km") * F.lit(0.04)),
                    2,
                ),
            )
        else:
            fare_udf = F.udf(_score_fare_py, DoubleType())
            scored = bookings.withColumn(
                "final_fare",
                fare_udf(
                    F.col("base_fare"),
                    F.col("distance_km"),
                    F.col("loyalty_tier"),
                    F.col("season_code"),
                    F.col("advance_days"),
                ),
            )

        summary = scored.groupBy("loyalty_tier", "season_code").agg(
            F.avg("final_fare").alias("avg_fare"),
            F.sum("final_fare").alias("total_revenue"),
        )
        row = summary.agg(
            F.count("*").alias("buckets"),
            F.sum("total_revenue").alias("grand_revenue"),
        ).collect()[0]
        emit_run_result(
            JOB_ID,
            args.variant,
            app_id,
            started_at,
            {
                "buckets": int(row["buckets"]),
                "grand_revenue": float(row["grand_revenue"] or 0.0),
            },
        )
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
