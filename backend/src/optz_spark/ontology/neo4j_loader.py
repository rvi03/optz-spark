"""Neo4j 5.x CE loader and causal query client for the Spark 3.5 ontology."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from neo4j import Driver, GraphDatabase, RoutingControl

from optz_spark.config import Settings, get_settings
from optz_spark.logging_utils import get_logger
from optz_spark.ontology.validator import (
    load_ontology_instances,
    validate_ontology_shacl,
)

logger = get_logger(__name__)

_CONSTRAINTS: tuple[str, ...] = (
    (
        "CREATE CONSTRAINT ontology_spark_config_id IF NOT EXISTS "
        "FOR (n:Ontology_SparkConfig) REQUIRE n.id IS UNIQUE"
    ),
    (
        "CREATE CONSTRAINT ontology_spark_config_key IF NOT EXISTS "
        "FOR (n:Ontology_SparkConfig) REQUIRE n.config_key IS UNIQUE"
    ),
    (
        "CREATE CONSTRAINT ontology_symptom_id IF NOT EXISTS "
        "FOR (n:Ontology_Symptom) REQUIRE n.id IS UNIQUE"
    ),
    (
        "CREATE CONSTRAINT ontology_root_cause_id IF NOT EXISTS "
        "FOR (n:Ontology_RootCause) REQUIRE n.id IS UNIQUE"
    ),
    (
        "CREATE CONSTRAINT ontology_action_id IF NOT EXISTS "
        "FOR (n:Ontology_OptimizationAction) REQUIRE n.id IS UNIQUE"
    ),
    (
        "CREATE CONSTRAINT ontology_doc_section_id IF NOT EXISTS "
        "FOR (n:Ontology_DocSection) REQUIRE n.id IS UNIQUE"
    ),
    (
        "CREATE CONSTRAINT ontology_error_sig_id IF NOT EXISTS "
        "FOR (n:Ontology_ErrorSignature) REQUIRE n.id IS UNIQUE"
    ),
    (
        "CREATE CONSTRAINT ontology_metric_id IF NOT EXISTS "
        "FOR (n:Ontology_Metric) REQUIRE n.id IS UNIQUE"
    ),
    (
        "CREATE CONSTRAINT ontology_tradeoff_id IF NOT EXISTS "
        "FOR (n:Ontology_Tradeoff) REQUIRE n.id IS UNIQUE"
    ),
    (
        "CREATE CONSTRAINT ontology_dep_rule_id IF NOT EXISTS "
        "FOR (n:Ontology_ConfigDependencyRule) REQUIRE n.id IS UNIQUE"
    ),
    (
        "CREATE CONSTRAINT ontology_conflict_rule_id IF NOT EXISTS "
        "FOR (n:Ontology_ConfigConflictRule) REQUIRE n.id IS UNIQUE"
    ),
)


class OntologyGraphStore:
    """Manages read-only :Ontology_* nodes and causal traversals in Neo4j."""

    def __init__(self, settings: Settings | None = None) -> None:
        """Initialize Neo4j driver for the static Spark 3.5 ontology graph.

        Args:
            settings: Optional Settings override.
        """
        self._settings = settings or get_settings()
        self._driver: Driver = GraphDatabase.driver(
            self._settings.neo4j_uri,
            auth=(self._settings.neo4j_user, self._settings.neo4j_password),
            connection_timeout=self._settings.neo4j_connection_timeout_seconds,
            connection_acquisition_timeout=(
                self._settings.neo4j_query_timeout_seconds
            ),
        )

    def close(self) -> None:
        """Close the underlying Neo4j Bolt driver."""
        self._driver.close()

    def __enter__(self) -> OntologyGraphStore:
        """Enter context manager."""
        return self

    def __exit__(self, *_: object) -> None:
        """Exit context manager and release Neo4j connections."""
        self.close()

    def load_verified_ontology(
        self,
        schema_path: Path,
        instances_path: Path,
        custom_shacl_path: Path,
        generated_dir: Path | None = None,
    ) -> dict[str, int]:
        """Validate via PySHACL and idempotently load :Ontology_* into Neo4j.

        Args:
            schema_path: Path to LinkML schema YAML.
            instances_path: Path to Spark 3.5 instance YAML.
            custom_shacl_path: Path to custom SHACL business rules TTL.
            generated_dir: Optional directory for compiled LinkML artifacts.

        Returns:
            Dictionary of loaded node counts by ontology label.

        Raises:
            ValueError: If PySHACL validation does not pass 100%.
        """
        shacl_res = validate_ontology_shacl(
            schema_path=schema_path,
            instances_path=instances_path,
            custom_shacl_path=custom_shacl_path,
            generated_dir=generated_dir,
        )
        if not shacl_res.conforms:
            raise ValueError(
                f"PySHACL validation failed ({shacl_res.violation_count} "
                f"violations):\n{shacl_res.report_text}"
            )

        dataset = load_ontology_instances(instances_path)
        with self._driver.session() as session:
            for stmt in _CONSTRAINTS:
                session.run(stmt).consume()

            self._merge_doc_sections(session, dataset.get("doc_sections") or [])
            self._merge_metrics(session, dataset.get("metrics") or [])
            self._merge_configs(session, dataset.get("configs") or [])
            self._merge_tradeoffs(session, dataset.get("tradeoffs") or [])
            self._merge_actions(session, dataset.get("actions") or [])
            self._merge_root_causes(session, dataset.get("root_causes") or [])
            self._merge_error_signatures(
                session, dataset.get("error_signatures") or []
            )
            self._merge_symptoms(session, dataset.get("symptoms") or [])
            self._merge_dependency_rules(
                session, dataset.get("dependency_rules") or []
            )
            self._merge_conflict_rules(
                session, dataset.get("conflict_rules") or []
            )

        stats = self.get_ontology_stats()
        logger.info("neo4j_ontology_loaded", **stats)
        return stats

    def _merge_doc_sections(
        self, session: Any, items: list[dict[str, Any]]
    ) -> None:
        session.run(
            """
            UNWIND $rows AS row
            MERGE (d:Ontology_DocSection {id: row.id})
            SET d.name = row.name,
                d.description = row.description,
                d.spark_version = row.spark_version,
                d.doc_file = row.doc_file,
                d.section_anchor = row.section_anchor,
                d.section_breadcrumb = row.section_breadcrumb,
                d.source_branch = row.source_branch,
                d.read_only = true
            """,
            rows=items,
        ).consume()

    def _merge_metrics(self, session: Any, items: list[dict[str, Any]]) -> None:
        session.run(
            """
            UNWIND $rows AS row
            MERGE (m:Ontology_Metric {id: row.id})
            SET m.name = row.name,
                m.description = row.description,
                m.spark_version = row.spark_version,
                m.parquet_table = row.parquet_table,
                m.column_name = row.column_name,
                m.unit = row.unit,
                m.raw_json_unit = coalesce(row.raw_json_unit, ''),
                m.conversion_rule = coalesce(row.conversion_rule, ''),
                m.read_only = true
            """,
            rows=items,
        ).consume()

    def _merge_configs(self, session: Any, items: list[dict[str, Any]]) -> None:
        session.run(
            """
            UNWIND $rows AS row
            MERGE (c:Ontology_SparkConfig {id: row.id})
            SET c.name = row.name,
                c.description = row.description,
                c.spark_version = row.spark_version,
                c.config_key = row.config_key,
                c.default_value = row.default_value,
                c.value_type = row.value_type,
                c.valid_range = row.valid_range,
                c.scope = row.scope,
                c.status = row.status,
                c.read_only = true
            WITH c, row
            UNWIND coalesce(row.documented_in, []) AS doc_id
            MATCH (d:Ontology_DocSection {id: doc_id})
            MERGE (c)-[:DOCUMENTED_IN]->(d)
            """,
            rows=items,
        ).consume()
        replacements = [
            {"id": c["id"], "rep_id": c["replacement_key"]}
            for c in items
            if c.get("replacement_key")
        ]
        if replacements:
            session.run(
                """
                UNWIND $rows AS row
                MATCH (c:Ontology_SparkConfig {id: row.id})
                MATCH (r:Ontology_SparkConfig {id: row.rep_id})
                MERGE (c)-[:REPLACED_BY]->(r)
                """,
                rows=replacements,
            ).consume()

    def _merge_tradeoffs(
        self, session: Any, items: list[dict[str, Any]]
    ) -> None:
        session.run(
            """
            UNWIND $rows AS row
            MERGE (t:Ontology_Tradeoff {id: row.id})
            SET t.name = row.name,
                t.description = row.description,
                t.spark_version = row.spark_version,
                t.risk_level = row.risk_level,
                t.impacted_resource = row.impacted_resource,
                t.mitigation_note = row.mitigation_note,
                t.read_only = true
            """,
            rows=items,
        ).consume()

    def _merge_actions(self, session: Any, items: list[dict[str, Any]]) -> None:
        session.run(
            """
            UNWIND $rows AS row
            MERGE (a:Ontology_OptimizationAction {id: row.id})
            SET a.name = row.name,
                a.description = row.description,
                a.spark_version = row.spark_version,
                a.action_type = row.action_type,
                a.priority_order = row.priority_order,
                a.read_only = true
            """,
            rows=items,
        ).consume()
        session.run(
            """
            UNWIND $rows AS row
            MATCH (a:Ontology_OptimizationAction {id: row.id})
            UNWIND coalesce(row.tunes_configs, []) AS cfg_id
            MATCH (c:Ontology_SparkConfig {id: cfg_id})
            MERGE (a)-[:TUNES_CONFIG]->(c)
            """,
            rows=items,
        ).consume()
        session.run(
            """
            UNWIND $rows AS row
            MATCH (a:Ontology_OptimizationAction {id: row.id})
            UNWIND coalesce(row.incurs_tradeoffs, []) AS trd_id
            MATCH (t:Ontology_Tradeoff {id: trd_id})
            MERGE (a)-[:INCURS_TRADEOFF]->(t)
            """,
            rows=items,
        ).consume()
        session.run(
            """
            UNWIND $rows AS row
            MATCH (a:Ontology_OptimizationAction {id: row.id})
            UNWIND coalesce(row.documented_in, []) AS doc_id
            MATCH (d:Ontology_DocSection {id: doc_id})
            MERGE (a)-[:DOCUMENTED_IN]->(d)
            """,
            rows=items,
        ).consume()

    def _merge_root_causes(
        self, session: Any, items: list[dict[str, Any]]
    ) -> None:
        session.run(
            """
            UNWIND $rows AS row
            MERGE (rc:Ontology_RootCause {id: row.id})
            SET rc.name = row.name,
                rc.description = row.description,
                rc.spark_version = row.spark_version,
                rc.bottleneck_family = row.bottleneck_family,
                rc.mechanism = row.mechanism,
                rc.read_only = true
            """,
            rows=items,
        ).consume()
        session.run(
            """
            UNWIND $rows AS row
            MATCH (rc:Ontology_RootCause {id: row.id})
            UNWIND coalesce(row.resolved_by, []) AS act_id
            MATCH (a:Ontology_OptimizationAction {id: act_id})
            MERGE (rc)-[:MITIGATED_BY]->(a)
            """,
            rows=items,
        ).consume()
        session.run(
            """
            UNWIND $rows AS row
            MATCH (rc:Ontology_RootCause {id: row.id})
            UNWIND coalesce(row.documented_in, []) AS doc_id
            MATCH (d:Ontology_DocSection {id: doc_id})
            MERGE (rc)-[:DOCUMENTED_IN]->(d)
            """,
            rows=items,
        ).consume()

    def _merge_error_signatures(
        self, session: Any, items: list[dict[str, Any]]
    ) -> None:
        session.run(
            """
            UNWIND $rows AS row
            MERGE (e:Ontology_ErrorSignature {id: row.id})
            SET e.name = row.name,
                e.description = row.description,
                e.spark_version = row.spark_version,
                e.regex_pattern = row.regex_pattern,
                e.source_event = row.source_event,
                e.read_only = true
            WITH e, row
            MATCH (rc:Ontology_RootCause {id: row.indicates_cause})
            MERGE (e)-[:INDICATES_CAUSE]->(rc)
            """,
            rows=items,
        ).consume()

    def _merge_symptoms(
        self, session: Any, items: list[dict[str, Any]]
    ) -> None:
        session.run(
            """
            UNWIND $rows AS row
            MERGE (s:Ontology_Symptom {id: row.id})
            SET s.name = row.name,
                s.description = row.description,
                s.spark_version = row.spark_version,
                s.detection_rule_id = row.detection_rule_id,
                s.default_severity = row.default_severity,
                s.read_only = true
            """,
            rows=items,
        ).consume()
        session.run(
            """
            UNWIND $rows AS row
            MATCH (s:Ontology_Symptom {id: row.id})
            UNWIND coalesce(row.measured_by, []) AS met_id
            MATCH (m:Ontology_Metric {id: met_id})
            MERGE (s)-[:MEASURED_BY]->(m)
            """,
            rows=items,
        ).consume()
        session.run(
            """
            UNWIND $rows AS row
            MATCH (s:Ontology_Symptom {id: row.id})
            UNWIND coalesce(row.indicates_causes, []) AS rc_id
            MATCH (rc:Ontology_RootCause {id: rc_id})
            MERGE (s)-[:INDICATES_CAUSE]->(rc)
            """,
            rows=items,
        ).consume()

    def _merge_dependency_rules(
        self, session: Any, items: list[dict[str, Any]]
    ) -> None:
        session.run(
            """
            UNWIND $rows AS row
            MERGE (dr:Ontology_ConfigDependencyRule {id: row.id})
            SET dr.name = row.name,
                dr.description = row.description,
                dr.spark_version = row.spark_version,
                dr.condition_expr = row.condition_expr,
                dr.violation_effect = row.violation_effect,
                dr.read_only = true
            WITH dr, row
            MATCH (src:Ontology_SparkConfig {id: row.source_config})
            MATCH (dep:Ontology_SparkConfig {id: row.depends_on_config})
            MERGE (src)-[r:DEPENDS_ON {rule_id: row.id}]->(dep)
            SET r.condition_expr = row.condition_expr,
                r.violation_effect = row.violation_effect
            MERGE (dr)-[:APPLIES_TO]->(src)
            """,
            rows=items,
        ).consume()

    def _merge_conflict_rules(
        self, session: Any, items: list[dict[str, Any]]
    ) -> None:
        session.run(
            """
            UNWIND $rows AS row
            MERGE (cr:Ontology_ConfigConflictRule {id: row.id})
            SET cr.name = row.name,
                cr.description = row.description,
                cr.spark_version = row.spark_version,
                cr.conflict_type = row.conflict_type,
                cr.invariant_expr = row.invariant_expr,
                cr.resolution = row.resolution,
                cr.read_only = true
            WITH cr, row
            MATCH (l:Ontology_SparkConfig {id: row.left_config})
            MATCH (r:Ontology_SparkConfig {id: row.right_config})
            MERGE (l)-[rel:CONFLICTS_WITH {rule_id: row.id}]->(r)
            SET rel.conflict_type = row.conflict_type,
                rel.invariant_expr = row.invariant_expr,
                rel.resolution = row.resolution
            MERGE (cr)-[:INVOLVES]->(l)
            MERGE (cr)-[:INVOLVES]->(r)
            """,
            rows=items,
        ).consume()

    def _verify_read_only_cypher(self, query: str) -> None:
        """Enforce read-only Cypher guardrails before executing read queries."""
        from optz_spark.mcp.guardrails import assert_read_only_cypher

        assert_read_only_cypher(query)

    def get_ontology_stats(self) -> dict[str, int]:
        """Return read-only counts of all :Ontology_* nodes and relationships.

        Returns:
            Mapping of ontology entity counts.
        """
        query = """
            MATCH (n)
            WHERE ANY(lbl IN labels(n) WHERE lbl STARTS WITH 'Ontology_')
            WITH labels(n)[0] AS label, COUNT(n) AS cnt
            RETURN label, cnt
            ORDER BY label
            """
        self._verify_read_only_cypher(query)
        records, _, _ = self._driver.execute_query(
            query,
            routing_=RoutingControl.READ,
        )
        return {str(r["label"]): int(r["cnt"]) for r in records}

    def trace_rule_to_actions(self, rule_id: str) -> list[dict[str, Any]]:
        """Traverse Symptom -> RootCause -> Action -> Configs -> Docs safely.

        Args:
            rule_id: Detection rule identifier such as ``DR-01``.

        Returns:
            Structured causal traversal paths with non-deprecated configs and
            ``branch-3.5`` documentation anchors.
        """
        query = """
            MATCH (s:Ontology_Symptom {detection_rule_id: $rule_id})
                  -[:INDICATES_CAUSE]->(rc:Ontology_RootCause)
                  -[:MITIGATED_BY]->(a:Ontology_OptimizationAction)
            OPTIONAL MATCH (a)-[:TUNES_CONFIG]->(c:Ontology_SparkConfig)
            OPTIONAL MATCH (a)-[:INCURS_TRADEOFF]->(t:Ontology_Tradeoff)
            OPTIONAL MATCH (a)-[:DOCUMENTED_IN]->(d:Ontology_DocSection)
            RETURN
                s.detection_rule_id AS rule_id,
                rc.bottleneck_family AS bottleneck_family,
                rc.name AS root_cause,
                rc.mechanism AS mechanism,
                a.id AS action_id,
                a.name AS action_name,
                a.action_type AS action_type,
                a.priority_order AS priority_order,
                COLLECT(DISTINCT c.config_key) AS config_keys,
                COLLECT(DISTINCT d.doc_file + d.section_anchor) AS doc_anchors,
                COLLECT(DISTINCT t.mitigation_note) AS tradeoffs
            ORDER BY priority_order ASC
            """
        self._verify_read_only_cypher(query)
        records, _, _ = self._driver.execute_query(
            query,
            rule_id=rule_id,
            routing_=RoutingControl.READ,
        )
        return [dict(r) for r in records]

    def get_config_relationships(
        self, config_keys: list[str]
    ) -> dict[str, list[dict[str, Any]]]:
        """Fetch DEPENDS_ON, CONFLICTS_WITH, and REPLACED_BY edges for keys.

        Args:
            config_keys: List of Spark 3.5 configuration keys.

        Returns:
            Dictionary with ``dependencies``, ``conflicts``, and
            ``replacements`` lists.
        """
        deps_q = """
            MATCH (src:Ontology_SparkConfig)-[r:DEPENDS_ON]->
                  (dep:Ontology_SparkConfig)
            WHERE src.config_key IN $keys
            RETURN
                r.rule_id AS rule_id,
                src.config_key AS source_config,
                dep.config_key AS depends_on_config,
                r.condition_expr AS condition_expr,
                r.violation_effect AS violation_effect
            """
        confs_q = """
            MATCH (l:Ontology_SparkConfig)-[r:CONFLICTS_WITH]-
                  (other:Ontology_SparkConfig)
            WHERE l.config_key IN $keys
            RETURN DISTINCT
                r.rule_id AS rule_id,
                l.config_key AS left_config,
                other.config_key AS right_config,
                r.conflict_type AS conflict_type,
                r.invariant_expr AS invariant_expr,
                r.resolution AS resolution
            """
        reps_q = """
            MATCH (old:Ontology_SparkConfig)-[:REPLACED_BY]->
                  (rep:Ontology_SparkConfig)
            WHERE old.config_key IN $keys
            RETURN
                old.config_key AS deprecated_key,
                rep.config_key AS replacement_key
            """
        self._verify_read_only_cypher(deps_q)
        self._verify_read_only_cypher(confs_q)
        self._verify_read_only_cypher(reps_q)
        deps, _, _ = self._driver.execute_query(
            deps_q,
            keys=config_keys,
            routing_=RoutingControl.READ,
        )
        confs, _, _ = self._driver.execute_query(
            confs_q,
            keys=config_keys,
            routing_=RoutingControl.READ,
        )
        reps, _, _ = self._driver.execute_query(
            reps_q,
            keys=config_keys,
            routing_=RoutingControl.READ,
        )
        return {
            "dependencies": [dict(r) for r in deps],
            "conflicts": [dict(r) for r in confs],
            "replacements": [dict(r) for r in reps],
        }
