"""End-to-end Spark 3.5 job submitter and DuckDB telemetry report pipeline."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from optz_spark.config import Settings, get_settings
from optz_spark.contracts import TelemetryReport
from optz_spark.logging_utils import get_logger
from optz_spark.storage import S3Store
from optz_spark.telemetry import DuckDBTelemetryEngine, SparkEventLogParser

logger = get_logger(__name__)


def _load_job_catalog(
    repo_root: Path,
) -> tuple[dict[str, str], dict[str, Any]]:
    """Dynamically load spark-jobs/catalog.py without mutating sys.path."""
    catalog_path = repo_root / "spark-jobs" / "catalog.py"
    spec = importlib.util.spec_from_file_location(
        "optz_spark_job_catalog", catalog_path
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load job catalog from {catalog_path}")
    module = importlib.util.module_from_spec(spec)
    import sys

    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    common_cfg: dict[str, str] = dict(module.COMMON_SUBMIT_CONFIGS)
    jobs: dict[str, Any] = dict(module.JOB_CATALOG)
    return common_cfg, jobs


class SparkJobRunner:
    """Executes curated Spark 3.5 jobs on Docker Spark and builds reports."""

    def __init__(
        self,
        settings: Settings | None = None,
        master_container: str = "optz-spark-master",
    ) -> None:
        """Initialize the Spark job runner.

        Args:
            settings: Optional Settings override.
            master_container: Docker container name running spark-submit.
        """
        self._settings = settings or get_settings()
        self._master_container = master_container
        self._s3 = S3Store(self._settings)
        self._parser = SparkEventLogParser()
        self._engine = DuckDBTelemetryEngine(self._settings)
        self._common_cfg, self._catalog = _load_job_catalog(
            self._settings.repo_root
        )

    @property
    def job_ids(self) -> list[str]:
        """Return ordered list of curated Spark 3.5 workload IDs."""
        return list(self._catalog.keys())

    def run_and_analyze(
        self,
        job_id: str,
        variant: str = "baseline",
        use_s3_duckdb: bool = True,
    ) -> TelemetryReport:
        """Submit a Spark 3.5 workload, parse/scrub logs, and analyze in DuckDB.

        Args:
            job_id: Catalog job identifier (e.g. ``job-skew-issue``).
            variant: ``baseline`` or ``patched``.
            use_s3_duckdb: Query Parquet directly over SeaweedFS via DuckDB
                ``httpfs`` when True, else local Parquet directory.

        Returns:
            Scrubbed and validated TelemetryReport.

        Raises:
            KeyError: If ``job_id`` is not in the catalog.
            RuntimeError: If spark-submit fails or no event log is produced.
        """
        if job_id not in self._catalog:
            raise KeyError(
                f"Unknown job_id '{job_id}'. Available: {self.job_ids}"
            )
        spec = self._catalog[job_id]
        self._s3.ensure_buckets()

        configs = dict(self._common_cfg)
        configs["spark.executor.instances"] = str(
            self._settings.spark_executor_instances
        )
        configs["spark.hadoop.fs.s3a.access.key"] = (
            self._settings.s3_access_key_id
        )
        configs["spark.hadoop.fs.s3a.secret.key"] = (
            self._settings.s3_secret_access_key
        )
        variant_cfg = (
            spec.patched_configs
            if variant == "patched"
            else spec.baseline_configs
        )
        configs.update(variant_cfg)

        cmd = [
            "docker",
            "exec",
            self._master_container,
            "/opt/spark/bin/spark-submit",
        ]
        for key, value in sorted(configs.items()):
            cmd.extend(["--conf", f"{key}={value}"])
        cmd.extend(
            [
                f"/opt/spark-jobs/{spec.script_name}",
                "--variant",
                variant,
                "--inject-canaries",
            ]
        )

        logger.info("spark_job_submitting", job_id=job_id, variant=variant)
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            timeout=300,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"spark-submit failed for {job_id} ({variant}) "
                f"[rc={proc.returncode}]:\n{proc.stderr[-2000:]}"
            )

        app_id: str | None = None
        for line in proc.stdout.splitlines():
            line_s = line.strip()
            if not line_s.startswith("{"):
                continue
            try:
                parsed = json.loads(line_s)
            except json.JSONDecodeError:
                continue
            if parsed.get("optz_job_result"):
                app_id = str(parsed["app_id"])
                break

        if not app_id:
            raise RuntimeError(
                f"Could not extract Spark app_id for {job_id} ({variant})."
            )

        event_prefix = f"event-logs/{app_id}"
        matched = self._s3.list_keys(
            self._settings.s3_logs_bucket, prefix=event_prefix
        )
        if not matched:
            raise RuntimeError(
                f"No Spark event log found under s3://"
                f"{self._settings.s3_logs_bucket}/{event_prefix}"
            )

        parquet_root = self._settings.repo_root / "data" / "parquet"
        reports_dir = self._settings.repo_root / "data" / "telemetry-reports"
        reports_dir.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory(prefix="optz_log_") as tmp_dir:
            parse_res = self._parser.parse_s3_key(
                s3_store=self._s3,
                logs_bucket=self._settings.s3_logs_bucket,
                key=event_prefix,
                work_dir=Path(tmp_dir),
                output_root=parquet_root,
                parquet_bucket=self._settings.s3_parquet_bucket,
            )

        query_prefix: str | Path = (
            parse_res.s3_parquet_prefix
            if (use_s3_duckdb and parse_res.s3_parquet_prefix)
            else parse_res.parquet_dir
        )
        report = self._engine.analyze(
            parquet_prefix=query_prefix,
            app_id=parse_res.app_id,
            job_id=job_id,
            run_variant=variant,
            scrub_audit=parse_res.scrub_audit,
        )

        report_path = reports_dir / f"{job_id}_{variant}.json"
        report_path.write_text(
            report.model_dump_json(indent=2), encoding="utf-8"
        )
        logger.info(
            "spark_job_report_saved",
            job_id=job_id,
            variant=variant,
            app_id=parse_res.app_id,
            report_path=str(report_path),
            findings=[f.rule_id for f in report.findings],
            redactions=report.scrub_audit.total_redactions,
        )
        return report
