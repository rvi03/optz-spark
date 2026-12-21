"""Strictly read-only FastMCP server for the Spark 3.5 ontology graph."""

from __future__ import annotations

import threading
import time
from functools import lru_cache
from typing import Any

from fastmcp import FastMCP
from neo4j.exceptions import Neo4jError, ServiceUnavailable

from optz_spark.config import Settings, get_settings
from optz_spark.logging_utils import get_logger
from optz_spark.mcp.guardrails import log_mcp_tool_call
from optz_spark.ontology.neo4j_loader import OntologyGraphStore
from optz_spark.ontology.validator import (
    SparkConfigValidator,
    load_ontology_instances,
)

logger = get_logger(__name__)
SERVER_NAME = "ontology-mcp"
_SNAPSHOT_CACHE_TTL_SECONDS = 60.0
_SNAPSHOT_CACHE_LOCK = threading.Lock()
_SNAPSHOT_CACHE: dict[bool, tuple[float, dict[str, Any]]] = {}


@lru_cache(maxsize=2)
def _load_local_ontology(instances_path_str: str) -> dict[str, Any]:
    """Load canonical Spark 3.5 ontology YAML once for offline fallback."""
    settings = get_settings()
    path = settings.repo_root / instances_path_str
    return load_ontology_instances(path)


@lru_cache(maxsize=2)
def _get_config_validator(instances_path_str: str) -> SparkConfigValidator:
    """Return cached deterministic Spark 3.5 config validator."""
    settings = get_settings()
    return SparkConfigValidator(settings.repo_root / instances_path_str)


def _trace_rule_from_yaml(
    rule_id: str, settings: Settings
) -> list[dict[str, Any]]:
    """Deterministic YAML fallback matching Neo4j trace_rule_to_actions."""
    data = _load_local_ontology("ontology/spark_35_instances.yaml")
    configs = {str(c["id"]): c for c in data.get("configs") or []}
    docs = {str(d["id"]): d for d in data.get("doc_sections") or []}
    tradeoffs = {str(t["id"]): t for t in data.get("tradeoffs") or []}
    actions = {str(a["id"]): a for a in data.get("actions") or []}
    causes = {str(rc["id"]): rc for rc in data.get("root_causes") or []}

    results: list[dict[str, Any]] = []
    for sym in data.get("symptoms") or []:
        if str(sym.get("detection_rule_id")) != rule_id:
            continue
        for rc_id in sym.get("indicates_causes") or []:
            rc = causes.get(str(rc_id))
            if not rc:
                continue
            for act_id in rc.get("resolved_by") or []:
                act = actions.get(str(act_id))
                if not act:
                    continue
                cfg_keys = [
                    str(configs[cid]["config_key"])
                    for cid in (act.get("tunes_configs") or [])
                    if cid in configs
                ]
                doc_anchors = [
                    f"{docs[did]['doc_file']}{docs[did]['section_anchor']}"
                    for did in (act.get("documented_in") or [])
                    if did in docs
                ]
                trd_notes = [
                    str(tradeoffs[tid]["mitigation_note"])
                    for tid in (act.get("incurs_tradeoffs") or [])
                    if tid in tradeoffs
                ]
                results.append(
                    {
                        "rule_id": rule_id,
                        "bottleneck_family": str(rc["bottleneck_family"]),
                        "root_cause": str(rc["name"]),
                        "mechanism": str(rc["mechanism"]),
                        "action_id": str(act["id"]),
                        "action_name": str(act["name"]),
                        "action_type": str(act["action_type"]),
                        "priority_order": int(act.get("priority_order", 1)),
                        "config_keys": cfg_keys,
                        "doc_anchors": doc_anchors,
                        "tradeoffs": trd_notes,
                    }
                )
    results.sort(key=lambda item: int(item["priority_order"]))
    _ = settings
    return results


def _relationships_from_yaml(
    config_keys: list[str],
) -> dict[str, list[dict[str, Any]]]:
    """Deterministic YAML fallback matching Neo4j get_config_relationships."""
    data = _load_local_ontology("ontology/spark_35_instances.yaml")
    by_id = {str(c["id"]): c for c in data.get("configs") or []}
    key_set = set(config_keys)

    dependencies: list[dict[str, Any]] = []
    for dep in data.get("dependency_rules") or []:
        src = by_id.get(str(dep["source_config"]))
        dst = by_id.get(str(dep["depends_on_config"]))
        if src and dst and str(src["config_key"]) in key_set:
            dependencies.append(
                {
                    "rule_id": str(dep["id"]),
                    "source_config": str(src["config_key"]),
                    "depends_on_config": str(dst["config_key"]),
                    "condition_expr": str(dep["condition_expr"]),
                    "violation_effect": str(dep["violation_effect"]),
                }
            )

    conflicts: list[dict[str, Any]] = []
    for conf in data.get("conflict_rules") or []:
        left = by_id.get(str(conf["left_config"]))
        right = by_id.get(str(conf["right_config"]))
        if not left or not right:
            continue
        if (
            str(left["config_key"]) in key_set
            or str(right["config_key"]) in key_set
        ):
            conflicts.append(
                {
                    "rule_id": str(conf["id"]),
                    "left_config": str(left["config_key"]),
                    "right_config": str(right["config_key"]),
                    "conflict_type": str(conf["conflict_type"]),
                    "invariant_expr": str(conf["invariant_expr"]),
                    "resolution": str(conf["resolution"]),
                }
            )

    replacements: list[dict[str, Any]] = []
    for cfg in data.get("configs") or []:
        rep_id = cfg.get("replacement_key")
        if rep_id and str(cfg["config_key"]) in key_set and rep_id in by_id:
            replacements.append(
                {
                    "deprecated_key": str(cfg["config_key"]),
                    "replacement_key": str(by_id[str(rep_id)]["config_key"]),
                }
            )
    return {
        "dependencies": dependencies,
        "conflicts": conflicts,
        "replacements": replacements,
    }


def ontology_trace_root_cause(
    rule_id: str,
    use_neo4j: bool = True,
) -> dict[str, Any]:
    """Traverse Symptom -> RootCause -> Action -> Configs -> Docs read-only.

    Args:
        rule_id: Detection rule identifier such as ``DR-01``.
        use_neo4j: Query Neo4j first when True, falling back to local YAML if
            Neo4j is unreachable.

    Returns:
        Structured causal traversal paths for Spark 3.5.
    """
    log_mcp_tool_call(
        SERVER_NAME,
        "ontology_trace_root_cause",
        {"rule_id": rule_id},
    )
    settings = get_settings()
    source = "yaml"
    paths: list[dict[str, Any]] = []
    if use_neo4j:
        try:
            with OntologyGraphStore(settings) as store:
                paths = store.trace_rule_to_actions(rule_id)
                source = "neo4j"
        except (Neo4jError, ServiceUnavailable, OSError) as exc:
            logger.warning(
                "ontology_neo4j_fallback", rule_id=rule_id, error=str(exc)
            )
    if not paths:
        paths = _trace_rule_from_yaml(rule_id, settings)
        source = "yaml"
    return {"rule_id": rule_id, "source": source, "paths": paths}


def ontology_validate_configs(
    configs: dict[str, str],
    strict_allowlist: bool = False,
) -> dict[str, Any]:
    """Validate Spark 3.5 config bundle against ontology & conflict rules.

    Args:
        configs: Mapping of Spark configuration key to string value.
        strict_allowlist: Reject any key outside the Spark 3.5 ontology
            allowlist when True.

    Returns:
        Dictionary with ``valid`` flag, violation list, and canonical
        config resolutions.
    """
    log_mcp_tool_call(
        SERVER_NAME,
        "ontology_validate_configs",
        {
            "config_count": len(configs),
            "strict_allowlist": strict_allowlist,
        },
    )
    validator = _get_config_validator("ontology/spark_35_instances.yaml")
    violations = validator.validate_bundle(
        configs, strict_allowlist=strict_allowlist
    )
    return {
        "valid": len(violations) == 0,
        "violation_count": len(violations),
        "violations": [v.model_dump(mode="json") for v in violations],
    }


def ontology_get_config_relationships(
    config_keys: list[str],
    use_neo4j: bool = True,
) -> dict[str, Any]:
    """Fetch DEPENDS_ON, CONFLICTS_WITH, and REPLACED_BY edges for Spark keys.

    Args:
        config_keys: List of Spark 3.5 configuration property names.
        use_neo4j: Prefer Neo4j when available, with YAML fallback.

    Returns:
        Dictionary containing dependencies, conflicts, and replacements.
    """
    log_mcp_tool_call(
        SERVER_NAME,
        "ontology_get_config_relationships",
        {"key_count": len(config_keys)},
    )
    settings = get_settings()
    if use_neo4j:
        try:
            with OntologyGraphStore(settings) as store:
                rels = store.get_config_relationships(config_keys)
                return {"source": "neo4j", **rels}
        except (Neo4jError, ServiceUnavailable, OSError) as exc:
            logger.warning("ontology_relationships_fallback", error=str(exc))
    return {"source": "yaml", **_relationships_from_yaml(config_keys)}


def ontology_get_graph_snapshot(use_neo4j: bool = True) -> dict[str, Any]:
    """Return a read-only ontology summary snapshot for Components Explorer.

    Args:
        use_neo4j: Query live Neo4j counts when True.

    Returns:
        Read-only node counts, sample causal nodes, and conflict edges.
    """
    log_mcp_tool_call(SERVER_NAME, "ontology_get_graph_snapshot", {})
    now = time.monotonic()
    with _SNAPSHOT_CACHE_LOCK:
        cached = _SNAPSHOT_CACHE.get(use_neo4j)
        if (
            cached is not None
            and (now - cached[0]) < _SNAPSHOT_CACHE_TTL_SECONDS
        ):
            return cached[1]

    settings = get_settings()
    data = _load_local_ontology("ontology/spark_35_instances.yaml")
    stats: dict[str, int] = {}
    source = "yaml"
    if use_neo4j:
        try:
            with OntologyGraphStore(settings) as store:
                stats = store.get_ontology_stats()
                source = "neo4j"
        except (Neo4jError, ServiceUnavailable, OSError) as exc:
            logger.warning("ontology_snapshot_fallback", error=str(exc))
    if not stats:
        stats = {
            "Ontology_SparkConfig": len(data.get("configs") or []),
            "Ontology_DocSection": len(data.get("doc_sections") or []),
            "Ontology_Symptom": len(data.get("symptoms") or []),
            "Ontology_RootCause": len(data.get("root_causes") or []),
            "Ontology_OptimizationAction": len(data.get("actions") or []),
            "Ontology_ConfigDependencyRule": len(
                data.get("dependency_rules") or []
            ),
            "Ontology_ConfigConflictRule": len(
                data.get("conflict_rules") or []
            ),
        }

    by_id = {str(c["id"]): c for c in data.get("configs") or []}
    nodes = [
        {
            "id": str(rc["id"]),
            "label": str(rc["name"]),
            "kind": "RootCause",
            "family": str(rc["bottleneck_family"]),
        }
        for rc in (data.get("root_causes") or [])[:10]
    ]
    edges = [
        {
            "id": str(conf["id"]),
            "source": str(
                by_id.get(str(conf["left_config"]), {}).get(
                    "config_key", conf["left_config"]
                )
            ),
            "target": str(
                by_id.get(str(conf["right_config"]), {}).get(
                    "config_key", conf["right_config"]
                )
            ),
            "relation": "CONFLICTS_WITH",
            "conflict_type": str(conf["conflict_type"]),
            "invariant": str(conf["invariant_expr"]),
            "resolution": str(conf.get("resolution", "")),
        }
        for conf in (data.get("conflict_rules") or [])
    ]
    dependencies = [
        {
            "id": str(dep["id"]),
            "source": str(
                by_id.get(str(dep["source_config"]), {}).get(
                    "config_key", dep["source_config"]
                )
            ),
            "target": str(
                by_id.get(str(dep["depends_on_config"]), {}).get(
                    "config_key", dep["depends_on_config"]
                )
            ),
            "relation": "DEPENDS_ON",
            "condition": str(dep["condition_expr"]),
            "violation_effect": str(dep.get("violation_effect", "")),
        }
        for dep in (data.get("dependency_rules") or [])
    ]

    # Build curated Neo4j-style knowledge graph nodes & edges covering the full
    # Symptom -> RootCause -> Action -> SparkConfig -> Tradeoff causal topology.
    graph_nodes: dict[str, dict[str, Any]] = {}
    graph_edges: list[dict[str, Any]] = []

    def _short_cfg(key: str) -> str:
        return (
            key.replace("spark.sql.adaptive.", "aqe.")
            .replace("spark.sql.", "sql.")
            .replace("spark.", "")
        )

    featured_rc_ids = {
        "rc:bn01_skew",
        "rc:bn02_spill",
        "rc:bn04_broadcast",
        "rc:bn06_small_files",
        "rc:bn09_python_udf",
        "rc:bn10_cache",
    }
    actions_by_id = {str(a["id"]): a for a in data.get("actions") or []}
    tradeoffs_by_id = {str(t["id"]): t for t in data.get("tradeoffs") or []}
    rc_by_id = {str(r["id"]): r for r in data.get("root_causes") or []}

    for sym in data.get("symptoms") or []:
        causes = [
            str(cid)
            for cid in (sym.get("indicates_causes") or [])
            if str(cid) in featured_rc_ids
        ]
        if not causes:
            continue
        sym_id = str(sym["id"])
        rule_id = str(sym.get("detection_rule_id", sym_id))
        graph_nodes[sym_id] = {
            "id": sym_id,
            "label": rule_id,
            "full_name": str(sym["name"]),
            "node_type": "Symptom",
            "description": str(sym.get("description", "")),
            "properties": {
                "rule_id": rule_id,
                "severity": str(sym.get("default_severity", "HIGH")),
            },
        }
        for rc_id in causes:
            graph_edges.append(
                {
                    "id": f"e-{sym_id}-{rc_id}",
                    "source": sym_id,
                    "target": rc_id,
                    "relation": "INDICATES",
                }
            )

    for rc_id in featured_rc_ids:
        rc = rc_by_id.get(rc_id)
        if not rc:
            continue
        family = str(rc.get("bottleneck_family", ""))
        graph_nodes[rc_id] = {
            "id": rc_id,
            "label": family,
            "full_name": str(rc["name"]),
            "node_type": "RootCause",
            "description": str(rc.get("mechanism", rc.get("description", ""))),
            "properties": {
                "bottleneck_family": family,
                "spark_version": str(rc.get("spark_version", "3.5.x")),
            },
        }
        for act_id in (rc.get("resolved_by") or [])[:1]:
            act = actions_by_id.get(str(act_id))
            if not act:
                continue
            graph_nodes[str(act_id)] = {
                "id": str(act_id),
                "label": str(act["name"]).split(" and ")[0][:22],
                "full_name": str(act["name"]),
                "node_type": "Action",
                "description": str(act.get("description", "")),
                "properties": {
                    "action_type": str(act.get("action_type", "HYBRID")),
                    "priority": str(act.get("priority_order", 1)),
                },
            }
            graph_edges.append(
                {
                    "id": f"e-{rc_id}-{act_id}",
                    "source": rc_id,
                    "target": str(act_id),
                    "relation": "RESOLVED_BY",
                }
            )
            for cfg_id in (act.get("tunes_configs") or [])[:3]:
                cfg = by_id.get(str(cfg_id))
                if not cfg:
                    continue
                cfg_key = str(cfg["config_key"])
                node_key = f"cfg:{cfg_key}"
                graph_nodes[node_key] = {
                    "id": node_key,
                    "label": _short_cfg(cfg_key),
                    "full_name": cfg_key,
                    "node_type": "SparkConfig",
                    "description": str(cfg.get("description", "")),
                    "properties": {
                        "default": str(cfg.get("default_value", "n/a")),
                        "scope": str(cfg.get("scope", "RUNTIME")),
                    },
                }
                graph_edges.append(
                    {
                        "id": f"e-{act_id}-{node_key}",
                        "source": str(act_id),
                        "target": node_key,
                        "relation": "TUNES",
                    }
                )
            for trd_id in (act.get("incurs_tradeoffs") or [])[:1]:
                trd = tradeoffs_by_id.get(str(trd_id))
                if not trd:
                    continue
                graph_nodes[str(trd_id)] = {
                    "id": str(trd_id),
                    "label": str(trd["name"])[:20],
                    "full_name": str(trd["name"]),
                    "node_type": "Tradeoff",
                    "description": str(trd.get("mitigation_note", "")),
                    "properties": {
                        "risk_level": str(trd.get("risk_level", "MEDIUM")),
                        "resource": str(trd.get("impacted_resource", "")),
                    },
                }
                graph_edges.append(
                    {
                        "id": f"e-{act_id}-{trd_id}",
                        "source": str(act_id),
                        "target": str(trd_id),
                        "relation": "INCURS",
                    }
                )

    snapshot = {
        "source": source,
        "spark_version": "3.5",
        "read_only": True,
        "stats": stats,
        "root_causes": nodes,
        "conflicts": edges,
        "dependencies": dependencies,
        "graph_nodes": list(graph_nodes.values()),
        "graph_edges": graph_edges,
    }
    with _SNAPSHOT_CACHE_LOCK:
        _SNAPSHOT_CACHE[use_neo4j] = (time.monotonic(), snapshot)
    return snapshot


def create_ontology_mcp() -> FastMCP:
    """Create and configure the read-only ``ontology-mcp`` FastMCP server.

    Returns:
        Configured FastMCP instance exposing read-only ontology tools.
    """
    server = FastMCP(
        name=SERVER_NAME,
        instructions=(
            "Strictly read-only Apache Spark 3.5 LinkML/PySHACL/Neo4j "
            "ontology traversal and configuration conflict validator."
        ),
    )
    server.tool()(ontology_trace_root_cause)
    server.tool()(ontology_validate_configs)
    server.tool()(ontology_get_config_relationships)
    server.tool()(ontology_get_graph_snapshot)
    return server


ontology_mcp = create_ontology_mcp()

if __name__ == "__main__":
    ontology_mcp.run()
