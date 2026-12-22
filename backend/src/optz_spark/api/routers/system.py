"""Health, readiness, Prometheus metrics, cluster info, and SPA fallback."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, status
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse

from optz_spark.api.state import CurrentUser, RuntimeDep
from optz_spark.health import check_all_services
from optz_spark.observability.metrics import METRICS

router = APIRouter(tags=["system"])

_CORE_READINESS_SERVICES: frozenset[str] = frozenset(
    {"postgres", "valkey", "seaweedfs_s3", "neo4j", "qdrant", "litellm"}
)
_RESERVED_STATIC_PREFIXES: tuple[str, ...] = (
    "api",
    "health",
    "docs",
    "redoc",
    "openapi.json",
    "metrics",
)


@router.get("/health/live")
def health_live() -> dict[str, str]:
    """Kubernetes liveness probe: zero downstream or database calls."""
    return {"status": "live"}


@router.get("/health/ready")
def health_ready(runtime: RuntimeDep) -> JSONResponse:
    """Kubernetes readiness probe validating core backing stores."""
    cfg = runtime.settings
    if not runtime.use_live_stores:
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={
                "status": "ready",
                "spark_version": "3.5",
                "llm_mode": cfg.effective_llm_mode,
                "services": [],
            },
        )
    statuses = check_all_services(cfg)
    core_ok = all(
        s.healthy for s in statuses if s.name in _CORE_READINESS_SERVICES
    )
    code = (
        status.HTTP_200_OK if core_ok else status.HTTP_503_SERVICE_UNAVAILABLE
    )
    return JSONResponse(
        status_code=code,
        content={
            "status": "ready" if core_ok else "degraded",
            "spark_version": "3.5",
            "llm_mode": cfg.effective_llm_mode,
            "services": [
                {"name": s.name, "healthy": s.healthy, "detail": s.detail}
                for s in statuses
            ],
        },
    )


@router.get("/metrics", response_class=PlainTextResponse)
def prometheus_metrics() -> PlainTextResponse:
    """Expose Prometheus 0.0.4 text metrics for scraping."""
    return PlainTextResponse(
        content=METRICS.render_prometheus(),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )


@router.get("/health")
def health_check(runtime: RuntimeDep) -> dict[str, Any]:
    """Return API liveness and downstream stack health summary."""
    cfg = runtime.settings
    if not runtime.use_live_stores:
        return {
            "status": "ok",
            "spark_version": "3.5",
            "llm_mode": cfg.effective_llm_mode,
            "services": [],
        }
    statuses = check_all_services(cfg)
    all_ok = all(s.healthy for s in statuses)
    return {
        "status": "ok" if all_ok else "degraded",
        "spark_version": "3.5",
        "llm_mode": cfg.effective_llm_mode,
        "services": [
            {"name": s.name, "healthy": s.healthy, "detail": s.detail}
            for s in statuses
        ],
    }


@router.get("/api/v1/cluster")
def get_cluster_info(
    user: CurrentUser,
    runtime: RuntimeDep,
) -> dict[str, Any]:
    """Return live Spark Standalone cluster capacity and job defaults."""
    _ = user
    public_configs = runtime.public_resource_configs
    driver_mem = public_configs.get("spark.driver.memory", "512m")
    exec_mem = public_configs.get("spark.executor.memory", "768m")
    exec_cores = int(public_configs.get("spark.executor.cores", "1"))
    exec_instances = int(public_configs.get("spark.executor.instances", "2"))
    master_url = public_configs.get("spark.master", "spark://spark-master:7077")
    fallback: dict[str, Any] = {
        "status": "CONFIGURED",
        "master_url": master_url,
        "spark_version": "3.5",
        "total_workers": exec_instances,
        "alive_workers": exec_instances,
        "total_cores": exec_instances * exec_cores,
        "used_cores": 0,
        "total_memory_mb": exec_instances * 1024,
        "used_memory_mb": 0,
        "driver_memory": driver_mem,
        "executor_memory": exec_mem,
        "executor_cores": exec_cores,
        "executor_instances": exec_instances,
        "workers": [],
    }
    if not runtime.use_live_stores:
        return fallback
    try:
        resp = httpx.get(
            f"{runtime.settings.spark_master_ui_url}/json/", timeout=3.0
        )
        if resp.status_code != 200:
            return fallback
        data = resp.json()
        raw_workers = data.get("workers", [])
        workers_out: list[dict[str, Any]] = []
        alive_count = 0
        for w in raw_workers:
            if not isinstance(w, dict):
                continue
            is_alive = str(w.get("state", "")).upper() == "ALIVE"
            if is_alive:
                alive_count += 1
            workers_out.append(
                {
                    "id": str(w.get("id", "")),
                    "host": str(w.get("host", "")),
                    "cores": int(w.get("cores", 0)),
                    "cores_used": int(w.get("coresused", 0)),
                    "memory_mb": int(w.get("memory", 0)),
                    "memory_used_mb": int(w.get("memoryused", 0)),
                    "state": str(w.get("state", "UNKNOWN")),
                }
            )
        return {
            "status": str(data.get("status", "ALIVE")),
            "master_url": str(data.get("url", master_url)),
            "spark_version": "3.5.5",
            "total_workers": len(workers_out),
            "alive_workers": alive_count,
            "total_cores": int(data.get("cores", 0)),
            "used_cores": int(data.get("coresused", 0)),
            "total_memory_mb": int(data.get("memory", 0)),
            "used_memory_mb": int(data.get("memoryused", 0)),
            "driver_memory": driver_mem,
            "executor_memory": exec_mem,
            "executor_cores": exec_cores,
            "executor_instances": exec_instances,
            "workers": workers_out,
        }
    except Exception:
        return fallback


def build_static_spa_router(static_root: Path) -> APIRouter | None:
    """Create a catch-all static SPA router when ``frontend/out`` is built.

    Args:
        static_root: Resolved path to the static Next.js export directory.

    Returns:
        APIRouter serving static files with path-traversal protection, or
        None when ``index.html`` is absent.
    """
    resolved_root = static_root.resolve()
    if not (resolved_root / "index.html").is_file():
        return None

    spa_router = APIRouter()

    @spa_router.get("/{full_path:path}", include_in_schema=False)
    def serve_static_ui(full_path: str) -> FileResponse:
        """Serve static Next.js export assets from ``frontend/out``."""
        cleaned = full_path.strip("/")
        first_seg = cleaned.split("/", 1)[0]
        if first_seg in _RESERVED_STATIC_PREFIXES:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Not found.",
            )
        candidate = (resolved_root / cleaned).resolve()
        if not candidate.is_relative_to(resolved_root):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Not found.",
            )
        if candidate.is_file():
            is_immutable = cleaned.startswith("_next/static/")
            headers = (
                {"Cache-Control": "public, max-age=31536000, immutable"}
                if is_immutable
                else {"Cache-Control": "no-store, must-revalidate"}
            )
            return FileResponse(candidate, headers=headers)
        if cleaned.startswith("_next/static/"):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Static asset not found.",
            )
        index_file = (candidate / "index.html").resolve()
        if index_file.is_relative_to(resolved_root) and index_file.is_file():
            return FileResponse(
                index_file,
                headers={"Cache-Control": "no-store, must-revalidate"},
            )
        not_found_page = resolved_root / "404.html"
        if not_found_page.is_file():
            return FileResponse(
                not_found_page, status_code=status.HTTP_404_NOT_FOUND
            )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Not found.",
        )

    return spa_router
