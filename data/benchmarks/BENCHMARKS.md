# Spark 3.5 Workload Benchmarks

- **Generated (UTC)**: `2026-12-22T16:29:11.250093+00:00`
- **Execution Mode**: `replay` (replays captured Spark 3.5 Parquet telemetry via DuckDB when Docker Spark is offline; run `make benchmark-live` against a running Docker Spark cluster for fresh end-to-end baseline + patched pairs)
- **Measured Pairs**: `2/6`
- **All Patched Presets SHACL-Valid**: `True`

## Baseline vs Patched Summary

| Workload | Baseline Wall Time | Patched Wall Time | Speedup | Disk Spill (Base -> Patched) | Shuffle Bytes (Base -> Patched) | Triggered Rules (Base -> Patched) |
| --- | --- | --- | --- | --- | --- | --- |
| `job-skew-issue` | 12.18s | 10.12s | 1.20x | 0 B -> 0 B | 19.2 MiB -> 13.4 MiB | DR-01, DR-06, DR-04 -> none |
| `job-memory-spill` | 15.47s | 11.29s | 1.37x | 189.5 MiB -> 0 B | 256.0 MiB -> 2.1 MiB | DR-02, DR-14 -> none |
| `job-missed-broadcast` | 10.37s | pending (run live) | pending | 0 B -> pending | 17.4 MiB -> pending | DR-03 -> pending |
| `job-small-files` | 14.04s | pending (run live) | pending | 0 B -> pending | 6.4 MiB -> pending | DR-04, DR-10 -> pending |
| `job-python-udf` | 12.35s | pending (run live) | pending | 0 B -> pending | 3.3 KiB -> pending | DR-12 -> pending |
| `job-cache-pressure` | 14.37s | pending (run live) | pending | 0 B -> pending | 38.3 MiB -> pending | DR-04, DR-03, DR-10 -> pending |

## Reproducing Benchmarks

```bash
# Auto mode: runs live on Docker Spark if running, else replays captured Parquet reports via DuckDB
make benchmark

# Force live baseline + patched execution on Docker Spark 3.5
make up && make benchmark-live
```

Machine-readable output: [latest_benchmarks.json](latest_benchmarks.json).
