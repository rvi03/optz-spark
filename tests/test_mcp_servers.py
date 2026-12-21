"""Unit tests for the four strictly read-only FastMCP tool servers."""

from __future__ import annotations

from pathlib import Path

import pytest

from optz_spark.mcp import (
    ReadOnlyViolationError,
    assert_read_only_cypher,
    assert_read_only_sql,
    assert_safe_parquet_prefix,
    assert_tenant_group_id,
    memory_mcp,
    ontology_get_config_relationships,
    ontology_get_graph_snapshot,
    ontology_mcp,
    ontology_trace_root_cause,
    spark_docs_mcp,
    telemetry_get_stage_skew,
    telemetry_get_stage_timeline,
    telemetry_mcp,
)
from optz_spark.telemetry.parser import SparkEventLogParser


@pytest.mark.asyncio
async def test_all_four_fastmcp_servers_register_read_only_tools() -> None:
    tel_tools = {t.name for t in await telemetry_mcp.list_tools()}
    ont_tools = {t.name for t in await ontology_mcp.list_tools()}
    mem_tools = {t.name for t in await memory_mcp.list_tools()}
    doc_tools = {t.name for t in await spark_docs_mcp.list_tools()}

    assert {
        "telemetry_get_report_summary",
        "telemetry_get_stage_skew",
        "telemetry_get_spill_stages",
        "telemetry_get_sql_plans",
        "telemetry_get_scan_tasks",
        "telemetry_get_storage_blocks",
        "telemetry_get_failures",
        "telemetry_get_stage_timeline",
    }.issubset(tel_tools)
    assert {
        "ontology_trace_root_cause",
        "ontology_validate_configs",
        "ontology_get_config_relationships",
        "ontology_get_graph_snapshot",
    }.issubset(ont_tools)
    assert {
        "memory_search_job_history",
        "memory_get_before_after_runs",
        "memory_list_playbooks",
    }.issubset(mem_tools)
    assert {
        "spark_docs_hybrid_search",
        "spark_docs_corrective_retrieve",
    }.issubset(doc_tools)

    # Confirm zero write/delete/mutate tool names exist on any MCP server.
    all_names = tel_tools | ont_tools | mem_tools | doc_tools
    for bad in ("delete", "write", "drop", "mutate", "update", "insert"):
        assert not any(bad in name for name in all_names)


def test_read_only_guardrails_block_mutations_and_traversals() -> None:
    assert_read_only_sql("SELECT stage_id FROM stages WHERE app_id = $app_id")
    assert_read_only_sql("WITH cte AS (SELECT 1) SELECT * FROM cte")

    for bad_sql in (
        "DROP TABLE tasks",
        "DELETE FROM stages",
        "INSERT INTO tasks VALUES (1)",
        "COPY tasks TO '/tmp/out.csv'",
        "PRAGMA database_list",
    ):
        with pytest.raises(ReadOnlyViolationError):
            assert_read_only_sql(bad_sql)

    assert_read_only_cypher("MATCH (n:Ontology_SparkConfig) RETURN n.id")
    for bad_cypher in (
        "CREATE (n:Evil {id: 1})",
        "MATCH (n) DETACH DELETE n",
        "MERGE (n:Node {id: 1}) SET n.x = 2",
    ):
        with pytest.raises(ReadOnlyViolationError):
            assert_read_only_cypher(bad_cypher)

    for bad_prefix in ("", "../secrets", "s3://bucket/x'; DROP TABLE a;--"):
        with pytest.raises(ReadOnlyViolationError):
            assert_safe_parquet_prefix(bad_prefix)

    for bad_tenant in ("", "   ", "*", "all"):
        with pytest.raises(ReadOnlyViolationError):
            assert_tenant_group_id(bad_tenant)


@pytest.mark.asyncio
async def test_ontology_mcp_tool_calls_validate_and_trace_cleanly() -> None:
    res = await ontology_mcp.call_tool(
        "ontology_validate_configs",
        {
            "configs": {
                "spark.sql.adaptive.enabled": "false",
                "spark.sql.adaptive.skewJoin.enabled": "true",
                "spark.sql.adaptive.coalescePartitions.minPartitionNum": "10",
            }
        },
    )
    payload = res.structured_content
    assert payload is not None
    assert payload["valid"] is False
    assert payload["violation_count"] >= 2

    trace = ontology_trace_root_cause("DR-01", use_neo4j=False)
    assert trace["paths"]
    assert trace["paths"][0]["bottleneck_family"] == "BN-01"

    rels = ontology_get_config_relationships(
        ["spark.sql.adaptive.skewJoin.enabled"], use_neo4j=False
    )
    assert any(
        d["depends_on_config"] == "spark.sql.adaptive.enabled"
        for d in rels["dependencies"]
    )

    snap = ontology_get_graph_snapshot(use_neo4j=False)
    assert snap["read_only"] is True
    assert snap["stats"]["Ontology_SparkConfig"] >= 60


def test_telemetry_mcp_reads_local_parquet_fixture(tmp_path: Path) -> None:
    log_file = tmp_path / "app-mcp-test-001"
    events = [
        (
            '{"Event":"SparkListenerApplicationStart","App ID":"app-mcp-001",'
            '"App Name":"skew_test","Timestamp":1000,"Spark Version":"3.5.5"}'
        ),
        (
            '{"Event":"SparkListenerStageSubmitted","Stage Info":{"Stage ID":0,'
            '"Stage Attempt ID":0,"Stage Name":"join","Number of Tasks":2,'
            '"Submission Time":1050}}'
        ),
        (
            '{"Event":"SparkListenerTaskEnd","Stage ID":0,'
            '"Stage Attempt ID":0,"Task Info":{"Task ID":1,"Index":0,'
            '"Attempt":0,"Launch Time":1100,"Finish Time":1300,'
            '"Executor ID":"1","Host":"w1","Failed":false},'
            '"Task Metrics":{"Executor Run Time":180,"Executor CPU Time":100,'
            '"JVM GC Time":10,'
            '"Shuffle Read Metrics":{"Remote Bytes Read":1024}}}'
        ),
        (
            '{"Event":"SparkListenerTaskEnd","Stage ID":0,'
            '"Stage Attempt ID":0,"Task Info":{"Task ID":2,"Index":1,'
            '"Attempt":0,"Launch Time":1100,"Finish Time":3100,'
            '"Executor ID":"2","Host":"w2","Failed":false},'
            '"Task Metrics":{"Executor Run Time":1950,"Executor CPU Time":900,'
            '"JVM GC Time":40,'
            '"Shuffle Read Metrics":{"Remote Bytes Read":81920}}}'
        ),
        (
            '{"Event":"SparkListenerStageCompleted","Stage Info":{"Stage ID":0,'
            '"Stage Attempt ID":0,"Stage Name":"join","Number of Tasks":2,'
            '"Submission Time":1050,"Completion Time":3150}}'
        ),
        ('{"Event":"SparkListenerApplicationEnd","Timestamp":3200}'),
    ]
    log_file.write_text("\n".join(events) + "\n", encoding="utf-8")

    parser = SparkEventLogParser()
    parsed = parser.parse_path(log_file, tmp_path / "pq")
    skew = telemetry_get_stage_skew(parsed.app_id, str(parsed.parquet_dir))
    assert len(skew["stages"]) == 1
    assert skew["stages"][0]["duration_skew_ratio"] > 1.0

    timeline = telemetry_get_stage_timeline(
        parsed.app_id, str(parsed.parquet_dir)
    )
    assert len(timeline["stages"]) == 1
    assert len(timeline["task_duration_quantiles"]) == 1
