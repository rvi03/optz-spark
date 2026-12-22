"""Ask AI query, conversation history, and history clearing routes."""

from __future__ import annotations

import json
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, status

from optz_spark.agents.ask_ai import AskAIRequest, AskAIResponse
from optz_spark.api.schemas import (
    AskAIClearHistoryRequest,
    AskAIClearHistoryResponse,
    AskAIHistoryItem,
    AskAIHistoryResponse,
)
from optz_spark.api.state import (
    ApiRuntime,
    CurrentUser,
    RuntimeDep,
    compute_comparison,
    extract_run_telemetry_fields,
    parse_json_dict,
)
from optz_spark.db.models import SparkRunRecord
from optz_spark.db.repository import (
    clear_ask_ai_messages,
    get_run_record,
    list_ask_ai_messages,
    list_run_records,
    save_ask_ai_message,
)

router = APIRouter(tags=["ask-ai"])


def _build_job_ask_context(
    runtime: ApiRuntime,
    job_id: str,
    tenant_id: str,
) -> dict[str, Any]:
    """Build a compact, tenant-isolated job rollup context for Ask AI."""
    spec = runtime.job_catalog[job_id]
    records = list_run_records(
        tenant_id=tenant_id,
        limit=50,
        job_id=job_id,
    )
    by_id = {r.run_id: r for r in records}
    ready_runs = [r for r in records if r.status == "READY"]
    failed_runs = [r for r in records if r.status == "FAILED"]

    latest_baseline = next(
        (r for r in ready_runs if r.variant == "baseline"),
        None,
    )
    latest_patched = next(
        (r for r in ready_runs if r.variant == "patched"),
        None,
    )

    best_comparison: dict[str, Any] | None = None
    if latest_patched is not None:
        parent = (
            by_id.get(latest_patched.parent_run_id)
            if latest_patched.parent_run_id
            else latest_baseline
        )
        if parent is not None:
            comp = compute_comparison(parent, latest_patched)
            if comp is not None:
                best_comparison = comp.model_dump(mode="json")

    bn_counts: dict[str, int] = {}
    latest_patch_changes: list[dict[str, Any]] = []
    for rec in ready_runs[:10]:
        _, _, _, _, _, _, bn_ids = extract_run_telemetry_fields(rec)
        for bn_id in set(bn_ids):
            bn_counts[bn_id] = bn_counts.get(bn_id, 0) + 1
        if not latest_patch_changes and rec.diagnosis_report_json:
            try:
                diag = json.loads(rec.diagnosis_report_json)
                patch = diag.get("patch") or {}
                changes = patch.get("config_changes") or []
                if isinstance(changes, list) and changes:
                    latest_patch_changes = changes[:5]
            except Exception:
                pass

    recurring_bns = [
        bn
        for bn, _ in sorted(
            bn_counts.items(), key=lambda item: item[1], reverse=True
        )
    ]

    def _brief_run(rec: SparkRunRecord | None) -> dict[str, Any] | None:
        if rec is None:
            return None
        (
            _,
            cpu_eff,
            gc_pct,
            _,
            finding_cnt,
            top_bn,
            _,
        ) = extract_run_telemetry_fields(rec)
        return {
            "run_id": rec.run_id,
            "variant": rec.variant,
            "status": rec.status,
            "duration_ms": rec.duration_ms,
            "disk_spill_bytes": rec.disk_spill_bytes,
            "cpu_efficiency_pct": cpu_eff,
            "gc_overhead_pct": gc_pct,
            "finding_count": finding_cnt,
            "top_bottleneck": top_bn,
            "verified": rec.verified,
        }

    config_diff_keys = sorted(
        key
        for key, val in spec.patched_configs.items()
        if spec.baseline_configs.get(key) != val
    )

    return {
        "job_id": spec.job_id,
        "title": spec.title,
        "domain": spec.domain,
        "expected_rules": list(spec.expected_rules),
        "expected_bottlenecks": list(spec.expected_bottlenecks),
        "doc_anchors": list(spec.doc_anchors),
        "baseline_configs": dict(spec.baseline_configs),
        "patched_configs": dict(spec.patched_configs),
        "config_diff_keys": config_diff_keys,
        "total_runs": len(records),
        "ready_runs": len(ready_runs),
        "failed_runs": len(failed_runs),
        "recurring_bottlenecks": recurring_bns,
        "latest_baseline": _brief_run(latest_baseline),
        "latest_patched": _brief_run(latest_patched),
        "best_comparison": best_comparison,
        "latest_patch_changes": latest_patch_changes,
    }


@router.post("/api/v1/ask-ai", response_model=AskAIResponse)
def ask_ai(
    payload: AskAIRequest,
    user: CurrentUser,
    runtime: RuntimeDep,
) -> AskAIResponse:
    """Answer a Job-level, Run-level, or Fleet Spark 3.5 question."""
    runtime.rate_limiter.enforce(
        scope="ask_ai",
        identifier=user.tenant_id,
        limit=runtime.settings.rate_limit_ask_ai_per_min,
        window_seconds=60,
    )
    run_ctx: dict[str, Any] | None = None
    resolved_job_id: str | None = payload.job_id

    if payload.run_id:
        rec = get_run_record(payload.run_id, tenant_id=user.tenant_id)
        if rec is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Run '{payload.run_id}' not found.",
            )
        resolved_job_id = resolved_job_id or rec.job_id

        comp_dict: dict[str, Any] | None = None
        if rec.parent_run_id:
            parent = get_run_record(rec.parent_run_id, tenant_id=user.tenant_id)
            if parent is not None:
                comp = compute_comparison(parent, rec)
                if comp is not None:
                    comp_dict = comp.model_dump(mode="json")
        else:
            recent_same_job = list_run_records(
                tenant_id=user.tenant_id,
                limit=25,
                job_id=rec.job_id,
            )
            for child in recent_same_job:
                if (
                    child.parent_run_id == rec.run_id
                    and child.status == "READY"
                ):
                    comp = compute_comparison(rec, child)
                    if comp is not None:
                        comp_dict = comp.model_dump(mode="json")
                    break

        run_ctx = {
            "run_id": rec.run_id,
            "job_id": rec.job_id,
            "variant": rec.variant,
            "status": rec.status,
            "duration_ms": rec.duration_ms,
            "disk_spill_bytes": rec.disk_spill_bytes,
            "telemetry": (
                json.loads(rec.telemetry_report_json)
                if rec.telemetry_report_json
                else {}
            ),
            "diagnosis": (
                json.loads(rec.diagnosis_report_json)
                if rec.diagnosis_report_json
                else {}
            ),
            "comparison": comp_dict,
        }

    job_ctx: dict[str, Any] | None = None
    if resolved_job_id is not None:
        if resolved_job_id not in runtime.job_catalog:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Unknown Spark 3.5 job_id '{resolved_job_id}'.",
            )
        job_ctx = _build_job_ask_context(
            runtime=runtime,
            job_id=resolved_job_id,
            tenant_id=user.tenant_id,
        )
    elif payload.scope == "current_job":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "job_id (or run_id) is required when scope is 'current_job'."
            ),
        )

    stored_run_id = payload.run_id if payload.scope == "current_run" else None
    stored_job_id = (
        resolved_job_id
        if payload.scope in ("current_run", "current_job")
        else None
    )

    prior_records = list_ask_ai_messages(
        tenant_id=user.tenant_id,
        username=user.username,
        scope=payload.scope,
        run_id=stored_run_id,
        job_id=stored_job_id,
        limit=12,
    )
    conversation_history: list[dict[str, str]] = []
    for msg in prior_records[-6:]:
        parsed_resp = parse_json_dict(msg.response_json)
        gr = parsed_resp.get("guardrail")
        if isinstance(gr, dict) and gr.get("status") == "blocked":
            continue
        ans_text = str(parsed_resp.get("answer") or "")
        if ans_text:
            conversation_history.append(
                {
                    "question": msg.question,
                    "answer": ans_text,
                }
            )

    response = runtime.ask_assistant.answer(
        request=payload,
        tenant_id=user.tenant_id,
        run_context=run_ctx,
        job_context=job_ctx,
        conversation_history=conversation_history,
        use_live_stores=runtime.use_live_stores,
    )

    save_ask_ai_message(
        tenant_id=user.tenant_id,
        username=user.username,
        scope=payload.scope,
        run_id=stored_run_id,
        job_id=stored_job_id,
        question=payload.question,
        response_json=response.model_dump_json(),
    )
    return response


@router.get("/api/v1/ask-ai/history", response_model=AskAIHistoryResponse)
def get_ask_ai_history(
    user: CurrentUser,
    scope: Annotated[str | None, Query()] = None,
    run_id: Annotated[str | None, Query()] = None,
    job_id: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> AskAIHistoryResponse:
    """Return persisted Ask AI turns for the active tenant/user scope."""
    records = list_ask_ai_messages(
        tenant_id=user.tenant_id,
        username=user.username,
        scope=scope,
        run_id=run_id,
        job_id=job_id,
        limit=limit,
    )
    items = [
        AskAIHistoryItem(
            message_id=r.message_id,
            scope=r.scope,
            run_id=r.run_id,
            job_id=r.job_id,
            question=r.question,
            response=parse_json_dict(r.response_json),
            created_at=r.created_at,
        )
        for r in records
    ]
    return AskAIHistoryResponse(
        scope=scope,
        run_id=run_id,
        job_id=job_id,
        items=items,
    )


@router.post(
    "/api/v1/ask-ai/history/clear",
    response_model=AskAIClearHistoryResponse,
)
def clear_ask_ai_history(
    payload: AskAIClearHistoryRequest,
    user: CurrentUser,
) -> AskAIClearHistoryResponse:
    """Clear persisted Ask AI turns for the requested scope."""
    cleared = clear_ask_ai_messages(
        tenant_id=user.tenant_id,
        username=user.username,
        scope=payload.scope,
        run_id=payload.run_id,
        job_id=payload.job_id,
    )
    return AskAIClearHistoryResponse(cleared=cleared)
