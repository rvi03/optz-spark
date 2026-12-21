"""Unit tests for LinkML PySHACL ontology gates and Spark 3.5 config rules."""

from __future__ import annotations

import copy
import importlib.util
from typing import Any

from optz_spark.config import get_settings
from optz_spark.ontology import (
    SparkConfigValidator,
    load_ontology_instances,
    validate_dataset_shacl,
    validate_ontology_shacl,
)

REPO_ROOT = get_settings().repo_root
ONT_DIR = REPO_ROOT / "ontology"
SCHEMA_PATH = ONT_DIR / "spark_35_ontology.yaml"
INSTANCES_PATH = ONT_DIR / "spark_35_instances.yaml"
CUSTOM_SHACL_PATH = ONT_DIR / "spark_35_custom_shacl.ttl"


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


def test_config_validator_flags_deprecated_conflicts_and_typos() -> None:
    validator = SparkConfigValidator(INSTANCES_PATH)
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

    assert "DEP-05" in rule_ids
    assert "CNF-15" in rule_ids
    assert "KEY-UNKNOWN" in rule_ids
    assert "CNF-04" in rule_ids
    assert "CNF-01" in rule_ids
    assert "CNF-09" in rule_ids
    assert "CNF-08" in rule_ids

    fixed_key, score = validator.resolve_canonical_key(
        "spark.sql.adaptive.optimizeSkewInRebalancePartitions.enabled"
    )
    assert (
        fixed_key
        == "spark.sql.adaptive.optimizeSkewsInRebalancePartitions.enabled"
    )
    assert score >= 95.0


def test_config_validator_accepts_all_six_patched_job_presets() -> None:
    validator = SparkConfigValidator(INSTANCES_PATH)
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
