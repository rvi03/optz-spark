#!/usr/bin/env python3
"""Reproducible baseline-vs-patched benchmark runner for Spark 3.5 workloads.

Runs all six workloads in ``spark-jobs/catalog.py`` in either:
- ``live`` mode: submits baseline and patched variants to the Docker Spark 3.5
  cluster via ``SparkJobRunner.run_and_analyze`` and records live measurements.
- ``replay`` mode: loads real captured Spark 3.5 telemetry reports from
  ``data/telemetry-reports/`` (re-analyzing local Parquet tables when present),
  validates every patched config preset against the Spark 3.5 ontology, and
  reports exact measured deltas without fabricating missing patched runs.

Outputs:
- ``data/benchmarks/latest_benchmarks.json``
- ``data/benchmarks/BENCHMARKS.md``
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "backend" / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend" / "src"))

from optz_spark.config import get_settings  # noqa: E402
from optz_spark.contracts import TelemetryReport  # noqa: E402
from optz_spark.ontology.validator import SparkConfigValidator  # noqa: E402
from optz_spark.spark_runner import (  # noqa: E402
    SparkJobRunner,
    _load_job_catalog,
)
from optz_spark.telemetry import DuckDBTelemetryEngine  # noqa: E402

BenchmarkMode = Literal["auto", "live", "replay"]


@dataclass(frozen=True)
class VariantMetrics:
    """Measured telemetry metrics for a single workload variant run."""

    app_id: str
    duration_ms: float
    disk_spill_bytes: int
    shuffle_read_bytes: int
    shuffle_write_bytes: int
    shuffle_total_bytes: int
    triggered_rules: list[str]
    source: str


@dataclass(frozen=True)
class WorkloadBenchmarkRow:
    """Baseline vs patched benchmark comparison for one Spark 3.5 workload."""

    job_id: str
    title: str
    domain: str
    status: Literal["measured_pair", "baseline_only"]
    baseline: VariantMetrics | None
    patched: VariantMetrics | None
    speedup_ratio: float | None
    spill_reduction_bytes: int | None
    shuffle_reduction_bytes: int | None
    patched_shacl_violations: int


def _fmt_duration(ms: float | None) -> str:
    """Format milliseconds as human-readable seconds."""
    if ms is None:
        return "pending (run live)"
    return f"{ms / 1000.0:.2f}s"


def _fmt_bytes(num_bytes: int | None) -> str:
    """Format byte counts cleanly in B / KiB / MiB / GiB."""
    if num_bytes is None:
        return "pending"
    if num_bytes == 0:
        return "0 B"
    units = ("B", "KiB", "MiB", "GiB", "TiB")
    val = float(num_bytes)
    for unit in units:
        if abs(val) < 1024.0 or unit == units[-1]:
            if unit == "B":
                return f"{int(val)} B"
            return f"{val:.1f} {unit}"
        val /= 1024.0
    return f"{num_bytes} B"


def _is_spark_master_running(container_name: str = "optz-spark-master") -> bool:
    """Return True when the local Docker Spark master container is running."""
    try:
        proc = subprocess.run(
            [
                "docker",
                "inspect",
                "-f",
                "{{.State.Running}}",
                container_name,
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        return proc.returncode == 0 and proc.stdout.strip().lower() == "true"
    except Exception:
        return False


def _metrics_from_report(
    report: TelemetryReport, *, source: str
) -> VariantMetrics:
    """Extract comparable benchmark metrics from a TelemetryReport."""
    shuf_r = int(report.efficiency.total_shuffle_read_bytes)
    shuf_w = int(report.efficiency.total_shuffle_write_bytes)
    rules = list(dict.fromkeys(f.rule_id for f in report.findings))
    return VariantMetrics(
        app_id=report.application.app_id,
        duration_ms=round(float(report.application.duration_ms), 2),
        disk_spill_bytes=int(report.efficiency.total_disk_spill_bytes),
        shuffle_read_bytes=shuf_r,
        shuffle_write_bytes=shuf_w,
        shuffle_total_bytes=shuf_r + shuf_w,
        triggered_rules=rules,
        source=source,
    )


def _load_saved_report(
    repo_root: Path,
    engine: DuckDBTelemetryEngine,
    job_id: str,
    variant: str,
) -> VariantMetrics | None:
    """Load saved report, re-running DuckDB over local Parquet if present."""
    report_path = (
        repo_root / "data" / "telemetry-reports" / f"{job_id}_{variant}.json"
    )
    if not report_path.exists():
        return None
    saved = TelemetryReport.model_validate_json(
        report_path.read_text(encoding="utf-8")
    )
    local_parquet = (
        repo_root / "data" / "parquet" / f"app_id={saved.application.app_id}"
    )
    if local_parquet.exists():
        refreshed = engine.analyze(
            parquet_prefix=local_parquet,
            app_id=saved.application.app_id,
            job_id=job_id,
            run_variant=variant,
            scrub_audit=saved.scrub_audit,
        )
        return _metrics_from_report(
            refreshed,
            source=f"duckdb_replay:{local_parquet.relative_to(repo_root)}",
        )
    return _metrics_from_report(
        saved,
        source=f"saved_report:{report_path.relative_to(repo_root)}",
    )


def run_benchmarks(
    *,
    mode: BenchmarkMode = "auto",
    job_ids: list[str] | None = None,
    use_s3_duckdb: bool = True,
) -> dict[str, Any]:
    """Execute or replay baseline-vs-patched benchmarks for all six workloads.

    Args:
        mode: ``auto`` (use live Docker Spark if running, else replay),
            ``live`` (require Docker Spark cluster), or ``replay`` (local
            DuckDB replay of captured reports).
        job_ids: Optional subset of job IDs to benchmark.
        use_s3_duckdb: Passed to ``SparkJobRunner`` in live mode.

    Returns:
        Structured benchmark payload saved to JSON and rendered to Markdown.
    """
    settings = get_settings()
    repo_root = settings.repo_root
    _, catalog = _load_job_catalog(repo_root)
    validator = SparkConfigValidator(
        repo_root / "ontology" / "spark_35_instances.yaml"
    )
    engine = DuckDBTelemetryEngine(settings)

    effective_mode: Literal["live", "replay"]
    if mode == "auto":
        effective_mode = "live" if _is_spark_master_running() else "replay"
    else:
        effective_mode = mode

    target_ids = job_ids if job_ids else list(catalog.keys())
    runner = SparkJobRunner(settings) if effective_mode == "live" else None

    rows: list[WorkloadBenchmarkRow] = []
    for job_id in target_ids:
        spec = catalog[job_id]
        shacl_violations = len(validator.validate_bundle(spec.patched_configs))

        if effective_mode == "live" and runner is not None:
            base_rep = runner.run_and_analyze(
                job_id, variant="baseline", use_s3_duckdb=use_s3_duckdb
            )
            patch_rep = runner.run_and_analyze(
                job_id, variant="patched", use_s3_duckdb=use_s3_duckdb
            )
            base_m: VariantMetrics | None = _metrics_from_report(
                base_rep, source="live_spark_3.5"
            )
            patch_m: VariantMetrics | None = _metrics_from_report(
                patch_rep, source="live_spark_3.5"
            )
        else:
            base_m = _load_saved_report(repo_root, engine, job_id, "baseline")
            patch_m = _load_saved_report(repo_root, engine, job_id, "patched")

        speedup: float | None = None
        spill_delta: int | None = None
        shuffle_delta: int | None = None
        status: Literal["measured_pair", "baseline_only"] = "baseline_only"
        if base_m is not None and patch_m is not None:
            status = "measured_pair"
            if patch_m.duration_ms > 0:
                speedup = round(base_m.duration_ms / patch_m.duration_ms, 3)
            spill_delta = base_m.disk_spill_bytes - patch_m.disk_spill_bytes
            shuffle_delta = (
                base_m.shuffle_total_bytes - patch_m.shuffle_total_bytes
            )

        rows.append(
            WorkloadBenchmarkRow(
                job_id=job_id,
                title=spec.title,
                domain=spec.domain,
                status=status,
                baseline=base_m,
                patched=patch_m,
                speedup_ratio=speedup,
                spill_reduction_bytes=spill_delta,
                shuffle_reduction_bytes=shuffle_delta,
                patched_shacl_violations=shacl_violations,
            )
        )

    measured_pairs = [r for r in rows if r.status == "measured_pair"]
    speedups = [
        r.speedup_ratio for r in measured_pairs if r.speedup_ratio is not None
    ]
    avg_speedup = round(sum(speedups) / len(speedups), 3) if speedups else None

    payload: dict[str, Any] = {
        "generated_at": datetime.now(tz=UTC).isoformat(),
        "spark_version": "3.5",
        "execution_mode": effective_mode,
        "summary": {
            "total_workloads": len(rows),
            "measured_pairs": len(measured_pairs),
            "baseline_only": len(rows) - len(measured_pairs),
            "mean_measured_speedup_ratio": avg_speedup,
            "all_patched_configs_shacl_valid": all(
                r.patched_shacl_violations == 0 for r in rows
            ),
        },
        "workloads": [asdict(r) for r in rows],
    }

    out_dir = repo_root / "data" / "benchmarks"
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "latest_benchmarks.json"
    json_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    md_path = out_dir / "BENCHMARKS.md"
    md_path.write_text(_render_markdown(payload, rows), encoding="utf-8")
    return payload


def _render_markdown(
    payload: dict[str, Any], rows: list[WorkloadBenchmarkRow]
) -> str:
    """Render a clean Markdown benchmark report linked from README.md."""
    summary = payload["summary"]
    mode = payload["execution_mode"]
    lines = [
        "# Spark 3.5 Workload Benchmarks",
        "",
        f"- **Generated (UTC)**: `{payload['generated_at']}`",
        f"- **Execution Mode**: `{mode}` "
        "(replays captured Spark 3.5 Parquet telemetry via DuckDB when Docker "
        "Spark is offline; run `make benchmark-live` against a running Docker "
        "Spark cluster for fresh end-to-end baseline + patched pairs)",
        f"- **Measured Pairs**: `{summary['measured_pairs']}/"
        f"{summary['total_workloads']}`",
        f"- **All Patched Presets SHACL-Valid**: "
        f"`{summary['all_patched_configs_shacl_valid']}`",
        "",
        "## Baseline vs Patched Summary",
        "",
        "| Workload | Baseline Wall Time | Patched Wall Time | Speedup | "
        "Disk Spill (Base -> Patched) | Shuffle Bytes (Base -> Patched) | "
        "Triggered Rules (Base -> Patched) |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        base_dur = _fmt_duration(
            row.baseline.duration_ms if row.baseline else None
        )
        patch_dur = _fmt_duration(
            row.patched.duration_ms if row.patched else None
        )
        speedup_str = (
            f"{row.speedup_ratio:.2f}x"
            if row.speedup_ratio is not None
            else "pending"
        )
        base_spill = _fmt_bytes(
            row.baseline.disk_spill_bytes if row.baseline else None
        )
        patch_spill = _fmt_bytes(
            row.patched.disk_spill_bytes if row.patched else None
        )
        base_shuf = _fmt_bytes(
            row.baseline.shuffle_total_bytes if row.baseline else None
        )
        patch_shuf = _fmt_bytes(
            row.patched.shuffle_total_bytes if row.patched else None
        )
        base_rules = (
            ", ".join(row.baseline.triggered_rules) or "none"
            if row.baseline
            else "n/a"
        )
        patch_rules = (
            ", ".join(row.patched.triggered_rules) or "none"
            if row.patched
            else "pending"
        )
        lines.append(
            f"| `{row.job_id}` | {base_dur} | {patch_dur} | {speedup_str} | "
            f"{base_spill} -> {patch_spill} | {base_shuf} -> {patch_shuf} | "
            f"{base_rules} -> {patch_rules} |"
        )

    lines.extend(
        [
            "",
            "## Reproducing Benchmarks",
            "",
            "```bash",
            "# Auto mode: runs live on Docker Spark if running, else replays "
            "captured Parquet reports via DuckDB",
            "make benchmark",
            "",
            "# Force live baseline + patched execution on Docker Spark 3.5",
            "make up && make benchmark-live",
            "```",
            "",
            "Machine-readable output: "
            "[latest_benchmarks.json](latest_benchmarks.json).",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    """CLI entrypoint for reproducible Spark 3.5 workload benchmarks."""
    parser = argparse.ArgumentParser(
        description=(
            "Run or replay baseline-vs-patched benchmarks for all six "
            "Apache Spark 3.5 workloads."
        )
    )
    parser.add_argument(
        "--mode",
        choices=("auto", "live", "replay"),
        default="auto",
        help="Execution mode (default: auto).",
    )
    parser.add_argument(
        "--jobs",
        nargs="*",
        default=None,
        help="Optional subset of workload job IDs.",
    )
    parser.add_argument(
        "--local-parquet",
        action="store_true",
        help="Query local Parquet instead of S3/SeaweedFS in live mode.",
    )
    args = parser.parse_args()
    payload = run_benchmarks(
        mode=args.mode,
        job_ids=args.jobs,
        use_s3_duckdb=not args.local_parquet,
    )
    print(json.dumps(payload["summary"], indent=2))


if __name__ == "__main__":
    main()
