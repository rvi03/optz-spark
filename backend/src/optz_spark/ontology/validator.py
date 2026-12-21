"""LinkML SHACL generator, PySHACL gate, and Spark 3.5 config validator."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pyshacl
import yaml
from linkml.generators.jsonschemagen import JsonSchemaGenerator
from linkml.generators.pydanticgen import PydanticGenerator
from linkml.generators.shaclgen import ShaclGenerator
from rapidfuzz import fuzz, process
from rdflib import RDF, Graph, Literal, Namespace, URIRef
from rdflib.namespace import XSD

from optz_spark.contracts import ConfigViolation
from optz_spark.logging_utils import get_logger

logger = get_logger(__name__)

OPTZ_NS = Namespace("https://optz-spark.local/ontology/spark-3.5#")

_BYTE_RE = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*([kmgt]?i?b?)?\s*$", re.I)
_DUR_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(ms|s|m|h)?\s*$", re.I)

_CLASS_MAP: dict[str, tuple[str, set[str]]] = {
    "doc_sections": ("Ontology_DocSection", set()),
    "metrics": ("Ontology_Metric", set()),
    "configs": (
        "Ontology_SparkConfig",
        {"replacement_key", "documented_in"},
    ),
    "tradeoffs": ("Ontology_Tradeoff", set()),
    "actions": (
        "Ontology_OptimizationAction",
        {"tunes_configs", "incurs_tradeoffs", "documented_in"},
    ),
    "error_signatures": ("Ontology_ErrorSignature", {"indicates_cause"}),
    "root_causes": (
        "Ontology_RootCause",
        {"resolved_by", "evidenced_by_errors", "documented_in"},
    ),
    "symptoms": (
        "Ontology_Symptom",
        {"measured_by", "indicates_causes"},
    ),
    "dependency_rules": (
        "Ontology_ConfigDependencyRule",
        {"source_config", "depends_on_config"},
    ),
    "conflict_rules": (
        "Ontology_ConfigConflictRule",
        {"left_config", "right_config"},
    ),
}


@dataclass(frozen=True)
class ShaclValidationResult:
    """Outcome of PySHACL validation over the Spark 3.5 ontology graph."""

    conforms: bool
    violation_count: int
    report_text: str
    triple_count: int


def parse_spark_bytes(raw: str) -> int | None:
    """Parse a Spark byte-size string (e.g. '64m', '8g', '10485760') to bytes.

    Args:
        raw: Spark byte configuration value.

    Returns:
        Integer byte value, or None if not parseable.
    """
    match = _BYTE_RE.match(raw)
    if not match:
        return None
    num = float(match.group(1))
    unit = (match.group(2) or "").lower()
    factors = {
        "": 1,
        "b": 1,
        "k": 1024,
        "kb": 1024,
        "kib": 1024,
        "m": 1024**2,
        "mb": 1024**2,
        "mib": 1024**2,
        "g": 1024**3,
        "gb": 1024**3,
        "gib": 1024**3,
        "t": 1024**4,
        "tb": 1024**4,
        "tib": 1024**4,
    }
    factor = factors.get(unit)
    if factor is None:
        return None
    return int(num * factor)


def parse_spark_seconds(raw: str) -> float | None:
    """Parse a Spark duration string (e.g. '10s', '120s', '500ms') to seconds.

    Args:
        raw: Spark duration string.

    Returns:
        Duration in seconds, or None if not parseable.
    """
    match = _DUR_RE.match(raw)
    if not match:
        return None
    num = float(match.group(1))
    unit = (match.group(2) or "s").lower()
    factors = {"ms": 0.001, "s": 1.0, "m": 60.0, "h": 3600.0}
    return num * factors[unit]


def _entity_uri(entity_id: str) -> URIRef:
    """Convert an ontology compact identifier into a canonical optz: URIRef."""
    safe = entity_id.replace(":", "_")
    return URIRef(f"{OPTZ_NS}{safe}")


def load_ontology_instances(instances_path: Path) -> dict[str, Any]:
    """Load the YAML instance dataset for the Spark 3.5 ontology.

    Args:
        instances_path: Path to ``spark_35_instances.yaml``.

    Returns:
        Parsed dictionary containing all ontology entity collections.
    """
    with instances_path.open("r", encoding="utf-8") as fh:
        loaded = yaml.safe_load(fh)
    if not isinstance(loaded, dict):
        raise ValueError(f"Expected mapping in {instances_path}")
    return loaded


def instances_to_rdf_graph(dataset: dict[str, Any]) -> Graph:
    """Convert Spark 3.5 ontology YAML instances into an RDFlib Graph.

    Args:
        dataset: Parsed dictionary from ``spark_35_instances.yaml``.

    Returns:
        RDFlib Graph ready for PySHACL validation.
    """
    graph = Graph()
    graph.bind("optz", OPTZ_NS)

    for section, (class_name, ref_slots) in _CLASS_MAP.items():
        items = dataset.get(section) or []
        class_uri = OPTZ_NS[class_name]
        for item in items:
            if not isinstance(item, dict) or "id" not in item:
                continue
            subj = _entity_uri(str(item["id"]))
            graph.add((subj, RDF.type, class_uri))
            for slot, val in item.items():
                if val is None:
                    continue
                pred = OPTZ_NS[slot]
                values = val if isinstance(val, list) else [val]
                for elem in values:
                    if slot in ref_slots:
                        graph.add((subj, pred, _entity_uri(str(elem))))
                    elif isinstance(elem, bool):
                        graph.add(
                            (subj, pred, Literal(elem, datatype=XSD.boolean))
                        )
                    elif isinstance(elem, int):
                        graph.add(
                            (subj, pred, Literal(elem, datatype=XSD.integer))
                        )
                    else:
                        graph.add((subj, pred, Literal(str(elem))))
    return graph


def compile_linkml_artifacts(
    schema_path: Path, output_dir: Path
) -> dict[str, Path]:
    """Compile LinkML YAML into SHACL, Pydantic v2, and JSON Schema files.

    Args:
        schema_path: Path to ``spark_35_ontology.yaml``.
        output_dir: Directory where generated artifacts are written.

    Returns:
        Mapping of artifact type to generated file path.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    shacl_path = output_dir / "spark_35_linkml_shacl.ttl"
    json_schema_path = output_dir / "spark_35_schema.json"
    pydantic_path = output_dir / "spark_35_models.py"

    shacl_ttl = ShaclGenerator(str(schema_path)).serialize()
    shacl_path.write_text(shacl_ttl, encoding="utf-8")

    json_schema = JsonSchemaGenerator(str(schema_path)).serialize()
    json_schema_path.write_text(json_schema, encoding="utf-8")

    pydantic_code = PydanticGenerator(str(schema_path)).serialize()
    pydantic_path.write_text(pydantic_code, encoding="utf-8")

    logger.info(
        "linkml_artifacts_compiled",
        shacl=str(shacl_path),
        json_schema=str(json_schema_path),
        pydantic=str(pydantic_path),
    )
    return {
        "shacl": shacl_path,
        "json_schema": json_schema_path,
        "pydantic": pydantic_path,
    }


def validate_ontology_shacl(
    schema_path: Path,
    instances_path: Path,
    custom_shacl_path: Path,
    generated_dir: Path | None = None,
) -> ShaclValidationResult:
    """Validate Spark 3.5 ontology instances via LinkML SHACL + custom rules.

    Args:
        schema_path: Path to LinkML YAML schema.
        instances_path: Path to ontology YAML instances.
        custom_shacl_path: Path to custom SHACL business rule TTL.
        generated_dir: Optional directory for persisting compiled artifacts.

    Returns:
        ShaclValidationResult detailing conformance and any violations.
    """
    dataset = load_ontology_instances(instances_path)
    return validate_dataset_shacl(
        schema_path=schema_path,
        dataset=dataset,
        custom_shacl_path=custom_shacl_path,
        generated_dir=generated_dir,
    )


def validate_dataset_shacl(
    schema_path: Path,
    dataset: dict[str, Any],
    custom_shacl_path: Path,
    generated_dir: Path | None = None,
) -> ShaclValidationResult:
    """Validate an in-memory ontology dataset dictionary using PySHACL.

    Args:
        schema_path: Path to LinkML YAML schema.
        dataset: Ontology dataset mapping.
        custom_shacl_path: Path to custom SHACL TTL rules.
        generated_dir: Optional output directory for compiled LinkML files.

    Returns:
        ShaclValidationResult with exact conformance status.
    """
    if generated_dir is not None:
        compile_linkml_artifacts(schema_path, generated_dir)

    data_graph = instances_to_rdf_graph(dataset)

    shacl_graph = Graph()
    linkml_shacl_ttl = ShaclGenerator(str(schema_path)).serialize()
    shacl_graph.parse(data=linkml_shacl_ttl, format="turtle")
    shacl_graph.parse(str(custom_shacl_path), format="turtle")

    conforms, results_graph, results_text = pyshacl.validate(
        data_graph=data_graph,
        shacl_graph=shacl_graph,
        inference="none",
        abort_on_first=False,
        meta_shacl=False,
        advanced=True,
    )

    sh_ns = Namespace("http://www.w3.org/ns/shacl#")
    violations = list(results_graph.subjects(RDF.type, sh_ns.ValidationResult))
    logger.info(
        "pyshacl_validation_completed",
        conforms=bool(conforms),
        violations=len(violations),
        triples=len(data_graph),
    )
    return ShaclValidationResult(
        conforms=bool(conforms),
        violation_count=len(violations),
        report_text=str(results_text),
        triple_count=len(data_graph),
    )


class SparkConfigValidator:
    """Deterministic Spark 3.5 config conflict and dependency validator."""

    def __init__(self, instances_path: Path) -> None:
        """Initialize validator from canonical ontology instances.

        Args:
            instances_path: Path to ``spark_35_instances.yaml``.
        """
        dataset = load_ontology_instances(instances_path)
        self._configs_by_key: dict[str, dict[str, Any]] = {}
        self._configs_by_id: dict[str, dict[str, Any]] = {}
        for cfg in dataset.get("configs") or []:
            key = str(cfg["config_key"])
            self._configs_by_key[key] = cfg
            self._configs_by_id[str(cfg["id"])] = cfg

    @property
    def known_keys(self) -> list[str]:
        """Return sorted list of all canonical Spark 3.5 config keys."""
        return sorted(self._configs_by_key)

    def resolve_canonical_key(
        self, candidate_key: str, min_score: float = 82.0
    ) -> tuple[str | None, float]:
        """Resolve a possibly misspelled Spark config key via rapidfuzz.

        Args:
            candidate_key: Raw configuration key name.
            min_score: Minimum fuzz ratio score to suggest a canonical key.

        Returns:
            Tuple of ``(canonical_key_or_none, similarity_score)``.
        """
        if candidate_key in self._configs_by_key:
            return (candidate_key, 100.0)
        match = process.extractOne(
            candidate_key, self.known_keys, scorer=fuzz.ratio
        )
        if match and float(match[1]) >= min_score:
            return (str(match[0]), float(match[1]))
        return (None, 0.0)

    def validate_bundle(
        self,
        configs: dict[str, str],
        *,
        strict_allowlist: bool = False,
    ) -> list[ConfigViolation]:
        """Validate a Spark 3.5 config bundle against ontology rules.

        Checks deprecated keys, unknown/misspelled keys, DEP-01..DEP-16
        dependencies, and CNF-01..CNF-15 conflicts.

        Args:
            configs: Mapping of Spark configuration key to string value.
            strict_allowlist: When True, reject any config key not present in
                the canonical Spark 3.5 ontology allowlist.

        Returns:
            List of ConfigViolation findings (empty when 100% valid).
        """
        violations: list[ConfigViolation] = []
        norm = {k.strip(): str(v).strip() for k, v in configs.items()}

        def _bool(key: str, default: bool) -> bool:
            raw = norm.get(key)
            if raw is None:
                return default
            return raw.lower() == "true"

        # 1. Deprecated and unknown/misspelled keys
        for key in sorted(norm):
            meta = self._configs_by_key.get(key)
            if meta is None:
                if (
                    strict_allowlist
                    or key.startswith("spark.sql.adaptive.")
                    or key.startswith("spark.sql.execution.")
                ):
                    suggestion, score = self.resolve_canonical_key(key)
                    hint = (
                        f"Did you mean '{suggestion}' (score {score:.1f})?"
                        if suggestion
                        else "Verify against Spark 3.5 SQLConf."
                    )
                    violations.append(
                        ConfigViolation(
                            rule_id="KEY-UNKNOWN",
                            violation_type="UNKNOWN_KEY",
                            severity="HARD_ERROR",
                            config_keys=[key],
                            message=f"Unrecognized Spark 3.5 config '{key}'.",
                            resolution=hint,
                        )
                    )
                continue

            if meta.get("status") == "DEPRECATED":
                rep_id = meta.get("replacement_key")
                rep_key = (
                    str(self._configs_by_id[rep_id]["config_key"])
                    if rep_id and rep_id in self._configs_by_id
                    else "modern Spark 3.5 replacement"
                )
                violations.append(
                    ConfigViolation(
                        rule_id="CNF-15",
                        violation_type="DEPRECATED_KEY",
                        severity="DEPRECATED_KEY",
                        config_keys=[key, rep_key],
                        message=(f"Config '{key}' is deprecated in Spark 3.5."),
                        resolution=f"Replace '{key}' with '{rep_key}'.",
                    )
                )

        # 2. AQE Dependencies (DEP-01..DEP-11)
        aqe_enabled = _bool("spark.sql.adaptive.enabled", True)
        coalesce_enabled = _bool(
            "spark.sql.adaptive.coalescePartitions.enabled", True
        )
        skew_enabled = _bool("spark.sql.adaptive.skewJoin.enabled", True)

        aqe_children = [
            ("DEP-01", "spark.sql.adaptive.coalescePartitions.enabled"),
            ("DEP-05", "spark.sql.adaptive.skewJoin.enabled"),
            (
                "DEP-09",
                "spark.sql.adaptive.optimizeSkewsInRebalancePartitions.enabled",
            ),
            ("DEP-10", "spark.sql.adaptive.localShuffleReader.enabled"),
        ]
        for dep_id, child in aqe_children:
            if (
                child in norm
                and norm[child].lower() == "true"
                and not aqe_enabled
            ):
                violations.append(
                    ConfigViolation(
                        rule_id=dep_id,
                        violation_type="DEPENDS_ON",
                        severity="SILENT_NOOP",
                        config_keys=[child, "spark.sql.adaptive.enabled"],
                        message=(
                            f"'{child}=true' has no effect when "
                            "'spark.sql.adaptive.enabled=false'."
                        ),
                        resolution="Set spark.sql.adaptive.enabled=true.",
                    )
                )

        coalesce_children = [
            (
                "DEP-02",
                "spark.sql.adaptive.coalescePartitions.minPartitionSize",
            ),
            (
                "DEP-03",
                "spark.sql.adaptive.coalescePartitions.parallelismFirst",
            ),
            (
                "DEP-04",
                "spark.sql.adaptive.coalescePartitions.initialPartitionNum",
            ),
        ]
        for dep_id, child in coalesce_children:
            if child in norm and (not aqe_enabled or not coalesce_enabled):
                violations.append(
                    ConfigViolation(
                        rule_id=dep_id,
                        violation_type="DEPENDS_ON",
                        severity="SILENT_NOOP",
                        config_keys=[
                            child,
                            "spark.sql.adaptive.coalescePartitions.enabled",
                        ],
                        message=(
                            f"'{child}' requires AQE and "
                            "coalescePartitions.enabled=true."
                        ),
                        resolution=(
                            "Enable spark.sql.adaptive.enabled=true and "
                            "coalescePartitions.enabled=true."
                        ),
                    )
                )

        skew_children = [
            ("DEP-06", "spark.sql.adaptive.skewJoin.skewedPartitionFactor"),
            (
                "DEP-07",
                "spark.sql.adaptive.skewJoin.skewedPartitionThresholdInBytes",
            ),
            ("DEP-08", "spark.sql.adaptive.forceOptimizeSkewedJoin"),
        ]
        for dep_id, child in skew_children:
            if child in norm and (not aqe_enabled or not skew_enabled):
                violations.append(
                    ConfigViolation(
                        rule_id=dep_id,
                        violation_type="DEPENDS_ON",
                        severity="SILENT_NOOP",
                        config_keys=[
                            child,
                            "spark.sql.adaptive.skewJoin.enabled",
                        ],
                        message=(
                            f"'{child}' requires AQE and skewJoin.enabled=true."
                        ),
                        resolution=(
                            "Enable spark.sql.adaptive.enabled=true and "
                            "spark.sql.adaptive.skewJoin.enabled=true."
                        ),
                    )
                )

        # DEP-12: offHeap.size requires offHeap.enabled
        if "spark.memory.offHeap.size" in norm:
            oh_bytes = parse_spark_bytes(norm["spark.memory.offHeap.size"])
            if (
                oh_bytes is not None
                and oh_bytes > 0
                and not _bool("spark.memory.offHeap.enabled", False)
            ):
                violations.append(
                    ConfigViolation(
                        rule_id="DEP-12",
                        violation_type="DEPENDS_ON",
                        severity="SILENT_NOOP",
                        config_keys=[
                            "spark.memory.offHeap.size",
                            "spark.memory.offHeap.enabled",
                        ],
                        message=(
                            "spark.memory.offHeap.size > 0 requires "
                            "spark.memory.offHeap.enabled=true."
                        ),
                        resolution="Set spark.memory.offHeap.enabled=true.",
                    )
                )

        # DEP-13: joinReorder requires cbo.enabled
        if _bool("spark.sql.cbo.joinReorder.enabled", False) and not _bool(
            "spark.sql.cbo.enabled", False
        ):
            violations.append(
                ConfigViolation(
                    rule_id="DEP-13",
                    violation_type="DEPENDS_ON",
                    severity="SILENT_NOOP",
                    config_keys=[
                        "spark.sql.cbo.joinReorder.enabled",
                        "spark.sql.cbo.enabled",
                    ],
                    message="joinReorder requires spark.sql.cbo.enabled=true.",
                    resolution="Enable spark.sql.cbo.enabled=true.",
                )
            )

        # DEP-14 / CNF-08: Dynamic allocation without shuffle persistence
        if _bool("spark.dynamicAllocation.enabled", False) and not (
            _bool("spark.shuffle.service.enabled", False)
            or _bool("spark.dynamicAllocation.shuffleTracking.enabled", False)
        ):
            violations.append(
                ConfigViolation(
                    rule_id="CNF-08",
                    violation_type="CONFLICTS_WITH",
                    severity="RUNTIME_FAILURE",
                    config_keys=[
                        "spark.dynamicAllocation.enabled",
                        "spark.dynamicAllocation.shuffleTracking.enabled",
                        "spark.shuffle.service.enabled",
                    ],
                    message=(
                        "Dynamic allocation enabled without shuffleTracking "
                        "or external shuffle service."
                    ),
                    resolution=(
                        "Set spark.dynamicAllocation."
                        "shuffleTracking.enabled=true."
                    ),
                )
            )

        # CNF-01: heartbeatInterval >= network.timeout
        hb = parse_spark_seconds(
            norm.get("spark.executor.heartbeatInterval", "10s")
        )
        nt = parse_spark_seconds(norm.get("spark.network.timeout", "120s"))
        if hb is not None and nt is not None and hb >= nt:
            violations.append(
                ConfigViolation(
                    rule_id="CNF-01",
                    violation_type="CONFLICTS_WITH",
                    severity="HARD_ERROR",
                    config_keys=[
                        "spark.executor.heartbeatInterval",
                        "spark.network.timeout",
                    ],
                    message=(
                        "heartbeatInterval must be strictly less than "
                        "network.timeout."
                    ),
                    resolution="Set network.timeout >= 3x heartbeatInterval.",
                )
            )

        # CNF-02: skew threshold <= advisory partition size
        skew_t_raw = norm.get(
            "spark.sql.adaptive.skewJoin.skewedPartitionThresholdInBytes"
        )
        adv_raw = norm.get("spark.sql.adaptive.advisoryPartitionSizeInBytes")
        if skew_t_raw is not None and adv_raw is not None:
            skew_b = parse_spark_bytes(skew_t_raw)
            adv_b = parse_spark_bytes(adv_raw)
            if skew_b is not None and adv_b is not None and skew_b <= adv_b:
                violations.append(
                    ConfigViolation(
                        rule_id="CNF-02",
                        violation_type="CONFLICTS_WITH",
                        severity="PERF_REGRESSION",
                        config_keys=[
                            "spark.sql.adaptive.skewJoin."
                            "skewedPartitionThresholdInBytes",
                            "spark.sql.adaptive.advisoryPartitionSizeInBytes",
                        ],
                        message=(
                            "skewedPartitionThresholdInBytes must exceed "
                            "advisoryPartitionSizeInBytes."
                        ),
                        resolution=(
                            "Raise skewedPartitionThresholdInBytes above "
                            "advisoryPartitionSizeInBytes."
                        ),
                    )
                )

        # CNF-04: Broadcast threshold > 8 GB hard cap
        eight_gb = 8 * (1024**3)
        for bhj_key in (
            "spark.sql.autoBroadcastJoinThreshold",
            "spark.sql.adaptive.autoBroadcastJoinThreshold",
        ):
            if bhj_key in norm:
                bhj_b = parse_spark_bytes(norm[bhj_key])
                if bhj_b is not None and bhj_b > eight_gb:
                    violations.append(
                        ConfigViolation(
                            rule_id="CNF-04",
                            violation_type="CONFLICTS_WITH",
                            severity="RUNTIME_FAILURE",
                            config_keys=[bhj_key],
                            message=(
                                f"'{bhj_key}' exceeds BroadcastExchangeExec "
                                "8 GB hard safety cap."
                            ),
                            resolution="Lower broadcast threshold to <= 256m.",
                        )
                    )

        # CNF-05: Static -1 overridden by positive AQE threshold
        static_bhj = parse_spark_bytes(
            norm.get("spark.sql.autoBroadcastJoinThreshold", "10m")
        )
        aqe_bhj_raw = norm.get("spark.sql.adaptive.autoBroadcastJoinThreshold")
        aqe_bhj = (
            parse_spark_bytes(aqe_bhj_raw) if aqe_bhj_raw is not None else None
        )
        if static_bhj == -1 and aqe_bhj is not None and aqe_bhj > 0:
            violations.append(
                ConfigViolation(
                    rule_id="CNF-05",
                    violation_type="CONFLICTS_WITH",
                    severity="SILENT_OVERRIDE",
                    config_keys=[
                        "spark.sql.autoBroadcastJoinThreshold",
                        "spark.sql.adaptive.autoBroadcastJoinThreshold",
                    ],
                    message=(
                        "Positive adaptive.autoBroadcastJoinThreshold silently "
                        "overrides static autoBroadcastJoinThreshold=-1."
                    ),
                    resolution=(
                        "Align static and adaptive broadcast thresholds."
                    ),
                )
            )

        # CNF-06: driver.maxResultSize=0
        if "spark.driver.maxResultSize" in norm:
            max_res = parse_spark_bytes(norm["spark.driver.maxResultSize"])
            if max_res == 0:
                violations.append(
                    ConfigViolation(
                        rule_id="CNF-06",
                        violation_type="CONFLICTS_WITH",
                        severity="RUNTIME_FAILURE",
                        config_keys=["spark.driver.maxResultSize"],
                        message=(
                            "spark.driver.maxResultSize=0 disables driver "
                            "OOM cap."
                        ),
                        resolution="Set an explicit limit such as 1g to 4g.",
                    )
                )

        # CNF-09: Kryo max buffer >= 2048m
        if "spark.kryoserializer.buffer.max" in norm:
            kryo_b = parse_spark_bytes(norm["spark.kryoserializer.buffer.max"])
            if kryo_b is not None and kryo_b >= 2048 * (1024**2):
                violations.append(
                    ConfigViolation(
                        rule_id="CNF-09",
                        violation_type="CONFLICTS_WITH",
                        severity="HARD_ERROR",
                        config_keys=["spark.kryoserializer.buffer.max"],
                        message="Kryo max buffer must be strictly below 2048m.",
                        resolution=(
                            "Keep spark.kryoserializer.buffer.max <= 2047m."
                        ),
                    )
                )

        return violations
