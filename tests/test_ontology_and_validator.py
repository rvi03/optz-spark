"""Unit tests for LinkML PySHACL ontology gates and Spark 3.5 config rules."""

from __future__ import annotations

import copy
import importlib.util
from typing import Any

import pytest

from optz_spark.config import get_settings
from optz_spark.ontology import (
    SparkConfigValidator,
    load_ontology_instances,
    validate_dataset_shacl,
    validate_ontology_shacl,
)
from optz_spark.ontology.validator import (
    parse_spark_bytes,
    parse_spark_seconds,
)

REPO_ROOT = get_settings().repo_root
ONT_DIR = REPO_ROOT / "ontology"
SCHEMA_PATH = ONT_DIR / "spark_35_ontology.yaml"
INSTANCES_PATH = ONT_DIR / "spark_35_instances.yaml"
CUSTOM_SHACL_PATH = ONT_DIR / "spark_35_custom_shacl.ttl"


@pytest.fixture(scope="module")
def validator() -> SparkConfigValidator:
    return SparkConfigValidator(INSTANCES_PATH)


def test_pyshacl_conforms_100_percent_when_canonical_ontology_validated() -> (
    None
):
    result = validate_ontology_shacl(
        schema_path=SCHEMA_PATH,
        instances_path=INSTANCES_PATH,
        custom_shacl_path=CUSTOM_SHACL_PATH,
    )

    assert result.conforms is True
    assert result.violation_count == 0
    assert result.triple_count > 1000


def test_pyshacl_rejects_deprecated_config_when_replacement_key_missing() -> (
    None
):
    dataset = copy.deepcopy(load_ontology_instances(INSTANCES_PATH))
    for cfg in dataset["configs"]:
        if cfg["status"] == "DEPRECATED":
            cfg.pop("replacement_key", None)
            break

    result = validate_dataset_shacl(
        schema_path=SCHEMA_PATH,
        dataset=dataset,
        custom_shacl_path=CUSTOM_SHACL_PATH,
    )

    assert result.conforms is False
    assert result.violation_count >= 1


def test_pyshacl_rejects_action_when_tuning_deprecated_config() -> None:
    dataset = copy.deepcopy(load_ontology_instances(INSTANCES_PATH))
    dataset["actions"][0]["tunes_configs"].append("cfg:dep_min_part_num")

    result = validate_dataset_shacl(
        schema_path=SCHEMA_PATH,
        dataset=dataset,
        custom_shacl_path=CUSTOM_SHACL_PATH,
    )

    assert result.conforms is False
    assert result.violation_count >= 1


def test_config_validator_flags_deprecated_conflicts_and_typos(
    validator: SparkConfigValidator,
) -> None:
    bad_configs = {
        "spark.sql.adaptive.enabled": "false",
        "spark.sql.adaptive.skewJoin.enabled": "true",
        "spark.sql.adaptive.coalescePartitions.minPartitionNum": "10",
        "spark.sql.adaptive.optimizeSkewInRebalancePartitions.enabled": "true",
        "spark.sql.autoBroadcastJoinThreshold": "10g",
        "spark.executor.heartbeatInterval": "120s",
        "spark.network.timeout": "60s",
        "spark.kryoserializer.buffer.max": "2048m",
        "spark.dynamicAllocation.enabled": "true",
    }

    violations = validator.validate_bundle(bad_configs)
    rule_ids = {v.rule_id for v in violations}

    assert {
        "DEP-05",
        "CNF-15",
        "KEY-UNKNOWN",
        "CNF-04",
        "CNF-01",
        "CNF-09",
        "CNF-08",
    } <= rule_ids

    fixed_key, score = validator.resolve_canonical_key(
        "spark.sql.adaptive.optimizeSkewInRebalancePartitions.enabled"
    )
    assert (
        fixed_key
        == "spark.sql.adaptive.optimizeSkewsInRebalancePartitions.enabled"
    )
    assert score >= 95.0


def test_config_validator_accepts_all_six_patched_job_presets(
    validator: SparkConfigValidator,
) -> None:
    catalog_path = REPO_ROOT / "spark-jobs" / "catalog.py"
    spec = importlib.util.spec_from_file_location("test_job_cat", catalog_path)
    assert spec is not None and spec.loader is not None
    mod: Any = importlib.util.module_from_spec(spec)
    import sys

    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)

    for job_id, job_spec in mod.JOB_CATALOG.items():
        violations = validator.validate_bundle(job_spec.patched_configs)
        assert violations == [], f"Patched configs for {job_id}: {violations}"


@pytest.mark.parametrize(
    ("rule_id", "violating_bundle", "valid_bundle"),
    [
        (
            "DEP-01",
            {
                "spark.sql.adaptive.enabled": "false",
                "spark.sql.adaptive.coalescePartitions.enabled": "true",
            },
            {
                "spark.sql.adaptive.enabled": "true",
                "spark.sql.adaptive.coalescePartitions.enabled": "true",
            },
        ),
        (
            "DEP-02",
            {
                "spark.sql.adaptive.coalescePartitions.enabled": "false",
                "spark.sql.adaptive.coalescePartitions.minPartitionSize": "4m",
            },
            {
                "spark.sql.adaptive.enabled": "true",
                "spark.sql.adaptive.coalescePartitions.enabled": "true",
                "spark.sql.adaptive.coalescePartitions.minPartitionSize": "4m",
            },
        ),
        (
            "DEP-03",
            {
                "spark.sql.adaptive.coalescePartitions.enabled": "false",
                "spark.sql.adaptive.coalescePartitions.parallelismFirst": (
                    "false"
                ),
            },
            {
                "spark.sql.adaptive.enabled": "true",
                "spark.sql.adaptive.coalescePartitions.enabled": "true",
                "spark.sql.adaptive.coalescePartitions.parallelismFirst": (
                    "false"
                ),
            },
        ),
        (
            "DEP-04",
            {
                "spark.sql.adaptive.coalescePartitions.enabled": "false",
                "spark.sql.adaptive.coalescePartitions.initialPartitionNum": (
                    "32"
                ),
            },
            {
                "spark.sql.adaptive.enabled": "true",
                "spark.sql.adaptive.coalescePartitions.enabled": "true",
                "spark.sql.adaptive.coalescePartitions.initialPartitionNum": (
                    "32"
                ),
            },
        ),
        (
            "DEP-05",
            {
                "spark.sql.adaptive.enabled": "false",
                "spark.sql.adaptive.skewJoin.enabled": "true",
            },
            {
                "spark.sql.adaptive.enabled": "true",
                "spark.sql.adaptive.skewJoin.enabled": "true",
            },
        ),
        (
            "DEP-06",
            {
                "spark.sql.adaptive.skewJoin.enabled": "false",
                "spark.sql.adaptive.skewJoin.skewedPartitionFactor": "5",
            },
            {
                "spark.sql.adaptive.enabled": "true",
                "spark.sql.adaptive.skewJoin.enabled": "true",
                "spark.sql.adaptive.skewJoin.skewedPartitionFactor": "5",
            },
        ),
        (
            "DEP-07",
            {
                "spark.sql.adaptive.skewJoin.enabled": "false",
                "spark.sql.adaptive.skewJoin.skewedPartitionThresholdInBytes": (
                    "64m"
                ),
            },
            {
                "spark.sql.adaptive.enabled": "true",
                "spark.sql.adaptive.skewJoin.enabled": "true",
                "spark.sql.adaptive.skewJoin.skewedPartitionThresholdInBytes": (
                    "64m"
                ),
            },
        ),
        (
            "DEP-08",
            {
                "spark.sql.adaptive.skewJoin.enabled": "false",
                "spark.sql.adaptive.forceOptimizeSkewedJoin": "true",
            },
            {
                "spark.sql.adaptive.enabled": "true",
                "spark.sql.adaptive.skewJoin.enabled": "true",
                "spark.sql.adaptive.forceOptimizeSkewedJoin": "true",
            },
        ),
        (
            "DEP-09",
            {
                "spark.sql.adaptive.enabled": "false",
                (
                    "spark.sql.adaptive."
                    "optimizeSkewsInRebalancePartitions.enabled"
                ): "true",
            },
            {
                "spark.sql.adaptive.enabled": "true",
                (
                    "spark.sql.adaptive."
                    "optimizeSkewsInRebalancePartitions.enabled"
                ): "true",
            },
        ),
        (
            "DEP-10",
            {
                "spark.sql.adaptive.enabled": "false",
                "spark.sql.adaptive.localShuffleReader.enabled": "true",
            },
            {
                "spark.sql.adaptive.enabled": "true",
                "spark.sql.adaptive.localShuffleReader.enabled": "true",
            },
        ),
        (
            "DEP-12",
            {
                "spark.memory.offHeap.enabled": "false",
                "spark.memory.offHeap.size": "2g",
            },
            {
                "spark.memory.offHeap.enabled": "true",
                "spark.memory.offHeap.size": "2g",
            },
        ),
        (
            "DEP-13",
            {
                "spark.sql.cbo.enabled": "false",
                "spark.sql.cbo.joinReorder.enabled": "true",
            },
            {
                "spark.sql.cbo.enabled": "true",
                "spark.sql.cbo.joinReorder.enabled": "true",
            },
        ),
    ],
)
def test_every_depends_on_invariant_violated_and_satisfied(
    validator: SparkConfigValidator,
    rule_id: str,
    violating_bundle: dict[str, str],
    valid_bundle: dict[str, str],
) -> None:
    bad_rules = {v.rule_id for v in validator.validate_bundle(violating_bundle)}
    assert rule_id in bad_rules
    assert validator.validate_bundle(valid_bundle) == []


@pytest.mark.parametrize(
    ("rule_id", "violating_bundle", "valid_bundle"),
    [
        (
            "CNF-01",
            {
                "spark.executor.heartbeatInterval": "120s",
                "spark.network.timeout": "120s",
            },
            {
                "spark.executor.heartbeatInterval": "10s",
                "spark.network.timeout": "120s",
            },
        ),
        (
            "CNF-02",
            {
                "spark.sql.adaptive.skewJoin.skewedPartitionThresholdInBytes": (
                    "32m"
                ),
                "spark.sql.adaptive.advisoryPartitionSizeInBytes": "64m",
            },
            {
                "spark.sql.adaptive.skewJoin.skewedPartitionThresholdInBytes": (
                    "128m"
                ),
                "spark.sql.adaptive.advisoryPartitionSizeInBytes": "64m",
            },
        ),
        (
            "CNF-04",
            {"spark.sql.autoBroadcastJoinThreshold": "9g"},
            {"spark.sql.autoBroadcastJoinThreshold": "64m"},
        ),
        (
            "CNF-05",
            {
                "spark.sql.autoBroadcastJoinThreshold": "-1",
                "spark.sql.adaptive.autoBroadcastJoinThreshold": "64m",
            },
            {
                "spark.sql.autoBroadcastJoinThreshold": "64m",
                "spark.sql.adaptive.autoBroadcastJoinThreshold": "64m",
            },
        ),
        (
            "CNF-06",
            {"spark.driver.maxResultSize": "0"},
            {"spark.driver.maxResultSize": "2g"},
        ),
        (
            "CNF-08",
            {"spark.dynamicAllocation.enabled": "true"},
            {
                "spark.dynamicAllocation.enabled": "true",
                "spark.dynamicAllocation.shuffleTracking.enabled": "true",
            },
        ),
        (
            "CNF-09",
            {"spark.kryoserializer.buffer.max": "2048m"},
            {"spark.kryoserializer.buffer.max": "1024m"},
        ),
    ],
)
def test_every_conflicts_with_invariant_violated_and_satisfied(
    validator: SparkConfigValidator,
    rule_id: str,
    violating_bundle: dict[str, str],
    valid_bundle: dict[str, str],
) -> None:
    bad_rules = {v.rule_id for v in validator.validate_bundle(violating_bundle)}
    assert rule_id in bad_rules
    assert validator.validate_bundle(valid_bundle) == []


@pytest.mark.parametrize(
    ("deprecated_key", "expected_replacement"),
    [
        (
            "spark.sql.adaptive.coalescePartitions.minPartitionNum",
            "spark.sql.adaptive.coalescePartitions.minPartitionSize",
        ),
        (
            "spark.sql.adaptive.shuffle.targetPostShuffleInputSize",
            "spark.sql.adaptive.advisoryPartitionSizeInBytes",
        ),
        (
            "spark.sql.execution.arrow.enabled",
            "spark.sql.execution.arrow.pyspark.enabled",
        ),
        (
            "spark.sql.execution.arrow.fallback.enabled",
            "spark.sql.execution.arrow.pyspark.fallback.enabled",
        ),
    ],
)
def test_deprecated_keys_report_exact_spark_35_replacement(
    validator: SparkConfigValidator,
    deprecated_key: str,
    expected_replacement: str,
) -> None:
    violations = validator.validate_bundle({deprecated_key: "true"})
    dep_viols = [v for v in violations if v.violation_type == "DEPRECATED_KEY"]
    assert len(dep_viols) == 1
    assert dep_viols[0].config_keys == [deprecated_key, expected_replacement]
    assert expected_replacement in dep_viols[0].resolution


def test_fuzzy_suggestions_and_strict_allowlist_behavior(
    validator: SparkConfigValidator,
) -> None:
    # Close typo yields a suggestion
    match, score = validator.resolve_canonical_key(
        "spark.sql.adaptive.skewJoin.enable"
    )
    assert match == "spark.sql.adaptive.skewJoin.enabled"
    assert score >= 90.0

    # Completely unrelated key returns None below threshold
    no_match, low_score = validator.resolve_canonical_key("totally.unrelated.x")
    assert no_match is None
    assert low_score == 0.0

    # Non-strict mode permits arbitrary custom app configs, still blocks
    # misspelled spark.sql.adaptive.* keys.
    non_strict = validator.validate_bundle(
        {"spark.custom.app.tag": "prod"}, strict_allowlist=False
    )
    assert non_strict == []
    strict = validator.validate_bundle(
        {"spark.custom.app.tag": "prod"}, strict_allowlist=True
    )
    assert any(v.rule_id == "KEY-UNKNOWN" for v in strict)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("0", 0),
        ("-1", -1),
        ("1024", 1024),
        ("10b", 10),
        ("4k", 4 * 1024),
        ("4kb", 4 * 1024),
        ("4kib", 4 * 1024),
        ("64m", 64 * 1024**2),
        ("64MB", 64 * 1024**2),
        ("64MiB", 64 * 1024**2),
        ("1.5g", int(1.5 * 1024**3)),
        ("2GiB", 2 * 1024**3),
        ("1t", 1024**4),
        ("  128m  ", 128 * 1024**2),
        ("", None),
        ("abc", None),
        ("64x", None),
    ],
)
def test_parse_spark_bytes_edge_cases(raw: str, expected: int | None) -> None:
    assert parse_spark_bytes(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("500ms", 0.5),
        ("10s", 10.0),
        ("120", 120.0),
        ("2m", 120.0),
        ("1.5h", 5400.0),
        ("  30S  ", 30.0),
        ("", None),
        ("abc", None),
        ("-5s", None),
        ("10d", None),
    ],
)
def test_parse_spark_seconds_edge_cases(
    raw: str, expected: float | None
) -> None:
    assert parse_spark_seconds(raw) == expected
