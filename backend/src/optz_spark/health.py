"""Health-check utilities for all local Optz-Spark infrastructure services."""

from __future__ import annotations

import socket
from dataclasses import dataclass

import httpx
import redis
from neo4j import GraphDatabase

from optz_spark.config import Settings, get_settings
from optz_spark.storage import S3Store


@dataclass(frozen=True)
class ServiceHealth:
    """Health status for an individual infrastructure service."""

    name: str
    healthy: bool
    detail: str


def _check_tcp(host: str, port: int, timeout: float = 3.0) -> bool:
    """Return True if a TCP socket connects to host:port."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def check_all_services(settings: Settings | None = None) -> list[ServiceHealth]:
    """Verify connectivity and readiness across every local stack service.

    Args:
        settings: Optional Settings override.

    Returns:
        List of ServiceHealth entries for all core infrastructure dependencies.
    """
    cfg = settings or get_settings()
    results: list[ServiceHealth] = []

    # 1. SeaweedFS S3 read/write/delete parity
    try:
        store = S3Store(cfg)
        ok = store.verify_parity()
        results.append(
            ServiceHealth(
                name="seaweedfs_s3",
                healthy=ok,
                detail="S3 put/get/delete parity verified"
                if ok
                else "Parity payload mismatch",
            )
        )
    except Exception as exc:
        results.append(ServiceHealth("seaweedfs_s3", False, str(exc)))

    # 2. PostgreSQL TCP readiness
    pg_ok = _check_tcp(cfg.postgres_host, cfg.postgres_port)
    results.append(
        ServiceHealth(
            name="postgres",
            healthy=pg_ok,
            detail=f"{cfg.postgres_host}:{cfg.postgres_port} reachable"
            if pg_ok
            else "TCP connection refused",
        )
    )

    # 3. Neo4j Bolt query verification
    try:
        with GraphDatabase.driver(
            cfg.neo4j_uri,
            auth=(cfg.neo4j_user, cfg.neo4j_password),
            connection_timeout=cfg.neo4j_connection_timeout_seconds,
        ) as driver:
            driver.verify_connectivity()
            records, _, _ = driver.execute_query("RETURN 1 AS ok")
            ok = bool(records and records[0]["ok"] == 1)
        results.append(ServiceHealth("neo4j", ok, "Bolt RETURN 1 succeeded"))
    except Exception as exc:
        results.append(ServiceHealth("neo4j", False, str(exc)))

    # 4. Qdrant HTTP readyz
    try:
        resp = httpx.get(f"{cfg.qdrant_url}/readyz", timeout=5.0)
        results.append(
            ServiceHealth(
                "qdrant",
                resp.status_code == 200,
                f"HTTP {resp.status_code}",
            )
        )
    except Exception as exc:
        results.append(ServiceHealth("qdrant", False, str(exc)))

    # 5. Valkey / Redis PING
    try:
        client = redis.Redis.from_url(cfg.redis_url, socket_timeout=3.0)
        pong = bool(client.ping())
        client.close()
        results.append(ServiceHealth("valkey", pong, "PONG" if pong else "No"))
    except Exception as exc:
        results.append(ServiceHealth("valkey", False, str(exc)))

    # 6. LiteLLM Gateway
    try:
        resp = httpx.get(f"{cfg.litellm_url}/health/liveliness", timeout=5.0)
        results.append(
            ServiceHealth(
                "litellm",
                resp.status_code == 200,
                f"HTTP {resp.status_code}",
            )
        )
    except Exception as exc:
        results.append(ServiceHealth("litellm", False, str(exc)))

    # 7. Spark 3.5 Standalone Master + configured Spark workers
    try:
        resp = httpx.get(f"{cfg.spark_master_ui_url}/json/", timeout=5.0)
        data = resp.json()
        alive_workers = [
            w for w in data.get("workers", []) if w.get("state") == "ALIVE"
        ]
        min_workers = max(1, cfg.spark_executor_instances)
        ok = resp.status_code == 200 and len(alive_workers) >= min_workers
        results.append(
            ServiceHealth(
                "spark_cluster",
                ok,
                f"status={data.get('status')} "
                f"alive_workers={len(alive_workers)}/{min_workers}",
            )
        )
    except Exception as exc:
        results.append(ServiceHealth("spark_cluster", False, str(exc)))

    return results
