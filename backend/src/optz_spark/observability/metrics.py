"""Thread-safe Prometheus text exposition metrics for Optz-Spark."""

from __future__ import annotations

import threading
from collections import defaultdict

_HTTP_BUCKETS: tuple[float, ...] = (
    0.005,
    0.01,
    0.025,
    0.05,
    0.1,
    0.25,
    0.5,
    1.0,
    2.5,
    5.0,
    10.0,
)

_SPARK_RUN_BUCKETS: tuple[float, ...] = (
    1.0,
    5.0,
    10.0,
    20.0,
    30.0,
    60.0,
    120.0,
    300.0,
)


def _escape_label(value: str) -> str:
    """Escape a Prometheus label value per text exposition format 0.0.4."""
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _fmt_labels(labels: dict[str, str]) -> str:
    if not labels:
        return ""
    pairs = [f'{k}="{_escape_label(v)}"' for k, v in sorted(labels.items())]
    return "{" + ",".join(pairs) + "}"


class MetricsRegistry:
    """In-process thread-safe metrics collector emitting Prometheus text."""

    def __init__(self) -> None:
        """Initialize metric counters, gauges, and histograms."""
        self._lock = threading.Lock()
        self._http_counts: dict[tuple[str, str, str], int] = defaultdict(int)
        self._http_dur_buckets: dict[tuple[str, str, str], int] = defaultdict(
            int
        )
        self._http_dur_sum: dict[tuple[str, str], float] = defaultdict(float)
        self._http_dur_count: dict[tuple[str, str], int] = defaultdict(int)
        self._active_sse: int = 0
        self._llm_tokens: dict[tuple[str, str, str], int] = defaultdict(int)
        self._llm_spend_usd: dict[tuple[str, str], float] = defaultdict(float)
        self._spark_dur_buckets: dict[tuple[str, str, str], int] = defaultdict(
            int
        )
        self._spark_dur_sum: dict[tuple[str, str], float] = defaultdict(float)
        self._spark_dur_count: dict[tuple[str, str], int] = defaultdict(int)
        self._rate_limit_rejects: dict[str, int] = defaultdict(int)

    def observe_http_request(
        self,
        *,
        method: str,
        path: str,
        status_code: int,
        duration_seconds: float,
    ) -> None:
        """Record an HTTP request status count and latency histogram sample."""
        status_str = str(status_code)
        dur = max(float(duration_seconds), 0.0)
        with self._lock:
            self._http_counts[(method, path, status_str)] += 1
            self._http_dur_sum[(method, path)] += dur
            self._http_dur_count[(method, path)] += 1
            for bound in _HTTP_BUCKETS:
                if dur <= bound:
                    self._http_dur_buckets[(method, path, str(bound))] += 1
            self._http_dur_buckets[(method, path, "+Inf")] += 1

    def inc_sse_streams(self, delta: int) -> None:
        """Adjust active SSE stream gauge by ``delta`` (+1 or -1)."""
        with self._lock:
            self._active_sse = max(0, self._active_sse + delta)

    def record_llm_usage(
        self,
        *,
        model: str,
        tier: str,
        prompt_tokens: int,
        completion_tokens: int,
        cost_usd: float,
    ) -> None:
        """Record LLM token counts and USD spend."""
        with self._lock:
            self._llm_tokens[(model, tier, "prompt")] += max(prompt_tokens, 0)
            self._llm_tokens[(model, tier, "completion")] += max(
                completion_tokens, 0
            )
            self._llm_spend_usd[(model, tier)] += max(float(cost_usd), 0.0)

    def observe_spark_run(
        self, *, job_id: str, variant: str, duration_seconds: float
    ) -> None:
        """Record a completed Spark 3.5 run duration histogram sample."""
        dur = max(float(duration_seconds), 0.0)
        with self._lock:
            self._spark_dur_sum[(job_id, variant)] += dur
            self._spark_dur_count[(job_id, variant)] += 1
            for bound in _SPARK_RUN_BUCKETS:
                if dur <= bound:
                    self._spark_dur_buckets[(job_id, variant, str(bound))] += 1
            self._spark_dur_buckets[(job_id, variant, "+Inf")] += 1

    def record_rate_limit_rejection(self, scope: str) -> None:
        """Increment HTTP 429 rate-limit rejection counter for ``scope``."""
        with self._lock:
            self._rate_limit_rejects[scope] += 1

    def render_prometheus(self) -> str:
        """Render all collected metrics in Prometheus 0.0.4 text format."""
        lines: list[str] = []
        with self._lock:
            lines.extend(
                [
                    "# HELP optz_http_requests_total Total HTTP requests.",
                    "# TYPE optz_http_requests_total counter",
                ]
            )
            for (method, path, status), cnt in sorted(
                self._http_counts.items()
            ):
                lbl = _fmt_labels(
                    {"method": method, "path": path, "status": status}
                )
                lines.append(f"optz_http_requests_total{lbl} {cnt}")

            lines.extend(
                [
                    "# HELP optz_http_request_duration_seconds "
                    "HTTP request latency in seconds.",
                    "# TYPE optz_http_request_duration_seconds histogram",
                ]
            )
            for (method, path), cnt in sorted(self._http_dur_count.items()):
                for bound in _HTTP_BUCKETS:
                    b_val = self._http_dur_buckets.get(
                        (method, path, str(bound)), 0
                    )
                    lbl = _fmt_labels(
                        {"le": str(bound), "method": method, "path": path}
                    )
                    lines.append(
                        f"optz_http_request_duration_seconds_bucket{lbl} "
                        f"{b_val}"
                    )
                inf_val = self._http_dur_buckets.get((method, path, "+Inf"), 0)
                inf_lbl = _fmt_labels(
                    {"le": "+Inf", "method": method, "path": path}
                )
                lines.append(
                    f"optz_http_request_duration_seconds_bucket{inf_lbl} "
                    f"{inf_val}"
                )
                base_lbl = _fmt_labels({"method": method, "path": path})
                lines.append(
                    f"optz_http_request_duration_seconds_sum{base_lbl} "
                    f"{self._http_dur_sum[(method, path)]:.6f}"
                )
                lines.append(
                    f"optz_http_request_duration_seconds_count{base_lbl} {cnt}"
                )

            lines.extend(
                [
                    "# HELP optz_active_sse_streams "
                    "Currently active SSE streams.",
                    "# TYPE optz_active_sse_streams gauge",
                    f"optz_active_sse_streams {self._active_sse}",
                ]
            )

            lines.extend(
                [
                    "# HELP optz_llm_tokens_total Total LLM tokens processed.",
                    "# TYPE optz_llm_tokens_total counter",
                ]
            )
            for (model, tier, kind), tok in sorted(self._llm_tokens.items()):
                lbl = _fmt_labels({"kind": kind, "model": model, "tier": tier})
                lines.append(f"optz_llm_tokens_total{lbl} {tok}")

            lines.extend(
                [
                    "# HELP optz_llm_spend_usd_total Total LLM spend in USD.",
                    "# TYPE optz_llm_spend_usd_total counter",
                ]
            )
            for (model, tier), usd in sorted(self._llm_spend_usd.items()):
                lbl = _fmt_labels({"model": model, "tier": tier})
                lines.append(f"optz_llm_spend_usd_total{lbl} {usd:.6f}")

            lines.extend(
                [
                    "# HELP optz_spark_run_duration_seconds "
                    "Spark 3.5 run duration in seconds.",
                    "# TYPE optz_spark_run_duration_seconds histogram",
                ]
            )
            for (job_id, variant), cnt in sorted(self._spark_dur_count.items()):
                for bound in _SPARK_RUN_BUCKETS:
                    b_val = self._spark_dur_buckets.get(
                        (job_id, variant, str(bound)), 0
                    )
                    lbl = _fmt_labels(
                        {
                            "job_id": job_id,
                            "le": str(bound),
                            "variant": variant,
                        }
                    )
                    lines.append(
                        f"optz_spark_run_duration_seconds_bucket{lbl} {b_val}"
                    )
                inf_val = self._spark_dur_buckets.get(
                    (job_id, variant, "+Inf"), 0
                )
                inf_lbl = _fmt_labels(
                    {"job_id": job_id, "le": "+Inf", "variant": variant}
                )
                lines.append(
                    f"optz_spark_run_duration_seconds_bucket{inf_lbl} {inf_val}"
                )
                base_lbl = _fmt_labels({"job_id": job_id, "variant": variant})
                lines.append(
                    f"optz_spark_run_duration_seconds_sum{base_lbl} "
                    f"{self._spark_dur_sum[(job_id, variant)]:.6f}"
                )
                lines.append(
                    f"optz_spark_run_duration_seconds_count{base_lbl} {cnt}"
                )

            lines.extend(
                [
                    "# HELP optz_rate_limit_rejections_total "
                    "Total HTTP 429 rate-limit rejections.",
                    "# TYPE optz_rate_limit_rejections_total counter",
                ]
            )
            for scope, cnt in sorted(self._rate_limit_rejects.items()):
                lbl = _fmt_labels({"scope": scope})
                lines.append(f"optz_rate_limit_rejections_total{lbl} {cnt}")

        return "\n".join(lines) + "\n"


METRICS = MetricsRegistry()
