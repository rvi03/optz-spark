"""SparkOptimizationSwarm class wiring the LangGraph graph and checkpointer."""

from __future__ import annotations

import uuid
from contextlib import nullcontext
from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, StateGraph

from optz_spark.agents.swarm.deterministic import build_deterministic_diagnosis
from optz_spark.agents.swarm.llm_parser import synthesize_patch_from_llm_json
from optz_spark.agents.swarm.nodes import (
    SwarmNodeContext,
    critic_verifier_node,
    deterministic_gate_node,
    docs_ontology_researcher_node,
    patch_architect_node,
    route_after_critic,
    telemetry_investigator_node,
)
from optz_spark.agents.swarm.state import (
    SwarmExecutionResult,
    SwarmState,
    TraceCallback,
    format_evidence_summary,
)
from optz_spark.config import Settings, get_settings
from optz_spark.contracts import (
    AgentTraceEvent,
    CitationSpan,
    ConfigViolation,
    DiagnosisReport,
    TelemetryReport,
)
from optz_spark.llm.gateway import GuardedLLMGateway, RunBudgetTracker
from optz_spark.logging_utils import get_logger
from optz_spark.observability.tracing import (
    ATTR_OUTPUT_VALUE,
    ATTR_SESSION_ID,
    traced_span,
)
from optz_spark.telemetry.scrubber import TelemetryScrubber

logger = get_logger(__name__)


class SparkOptimizationSwarm:
    """Bounded 4-Agent LangGraph Spark 3.5 diagnostic orchestrator."""

    def __init__(
        self,
        settings: Settings | None = None,
        gateway: GuardedLLMGateway | None = None,
        use_postgres_checkpointer: bool = False,
    ) -> None:
        """Initialize the LangGraph swarm and guarded LLM gateway."""
        self._settings = settings or get_settings()
        self._gateway = gateway or GuardedLLMGateway(self._settings)
        self._scrubber = TelemetryScrubber()
        self._use_postgres_checkpointer = use_postgres_checkpointer

    def close(self) -> None:
        """Close underlying HTTP/Redis clients cleanly."""
        self._gateway.close()

    def _build_deterministic_diagnosis(
        self,
        report: TelemetryReport,
        citations: list[CitationSpan],
        baseline_violations: list[ConfigViolation],
        retries: int,
        inject_bad_first_draft: bool,
    ) -> DiagnosisReport:
        """Build a deterministic grounded diagnosis (mock/fallback)."""
        return build_deterministic_diagnosis(
            report=report,
            citations=citations,
            baseline_violations=baseline_violations,
            retries=retries,
            inject_bad_first_draft=inject_bad_first_draft,
            scrubber=self._scrubber,
        )

    def _synthesize_patch_from_llm_json(
        self,
        parsed: dict[str, Any],
        report: TelemetryReport,
        citations: list[CitationSpan],
        baseline_violations: list[ConfigViolation],
        fallback: DiagnosisReport,
    ) -> DiagnosisReport:
        """Convert live Patch Architect JSON into a safe DiagnosisReport."""
        return synthesize_patch_from_llm_json(
            parsed=parsed,
            report=report,
            citations=citations,
            baseline_violations=baseline_violations,
            fallback=fallback,
            scrubber=self._scrubber,
        )

    def _build_graph(self, ctx: SwarmNodeContext) -> StateGraph[SwarmState]:
        """Construct the 5-node bounded LangGraph state machine."""
        builder: StateGraph[SwarmState] = StateGraph(SwarmState)
        builder.add_node(
            "deterministic_gate",
            lambda state: deterministic_gate_node(state, ctx),
        )
        builder.add_node(
            "telemetry_investigator",
            lambda state: telemetry_investigator_node(state, ctx),
        )
        builder.add_node(
            "docs_ontology_researcher",
            lambda state: docs_ontology_researcher_node(state, ctx),
        )
        builder.add_node(
            "patch_architect",
            lambda state: patch_architect_node(state, ctx),
        )
        builder.add_node(
            "critic_verifier",
            lambda state: critic_verifier_node(state, ctx),
        )

        builder.set_entry_point("deterministic_gate")
        builder.add_edge("deterministic_gate", "telemetry_investigator")
        builder.add_edge("telemetry_investigator", "docs_ontology_researcher")
        builder.add_edge("docs_ontology_researcher", "patch_architect")
        builder.add_edge("patch_architect", "critic_verifier")
        builder.add_conditional_edges(
            "critic_verifier",
            lambda state: route_after_critic(state, ctx),
            {"patch_architect": "patch_architect", END: END},
        )
        return builder

    def diagnose(
        self,
        *,
        report: TelemetryReport,
        tenant_id: str | None = None,
        run_id: str | None = None,
        use_live_stores: bool = True,
        inject_bad_first_draft: bool = False,
        trace_callback: TraceCallback | None = None,
    ) -> SwarmExecutionResult:
        """Execute the bounded 4-Agent LangGraph diagnostic swarm.

        Args:
            report: Structured TelemetryReport produced by DuckDB engine.
            tenant_id: Authenticated tenant namespace for Graphiti memory.
            run_id: Optional run identifier for checkpointing and tracing.
            use_live_stores: Query live DuckDB/Neo4j/Qdrant/Graphiti when True.
            inject_bad_first_draft: Test hook injecting a deprecated config on
                draft 0 to exercise Critic rejection and retry.
            trace_callback: Optional callback invoked on every trace event.

        Returns:
            SwarmExecutionResult containing verified DiagnosisReport and trace.
        """
        active_run_id = run_id or f"run-{uuid.uuid4().hex[:10]}"
        active_tenant = tenant_id or self._settings.default_tenant_id
        budget = RunBudgetTracker(
            run_id=active_run_id,
            max_cost_usd=self._settings.max_cost_per_run_usd,
            max_tokens=self._settings.max_tokens_per_run,
            max_steps=max(self._settings.max_agent_steps, 5),
        )
        ctx = SwarmNodeContext(
            run_id=active_run_id,
            tenant_id=active_tenant,
            report=report,
            settings=self._settings,
            gateway=self._gateway,
            scrubber=self._scrubber,
            budget=budget,
            is_mock_mode=self._settings.effective_llm_mode == "mock",
            use_live_stores=use_live_stores,
            trace_callback=trace_callback,
        )
        builder = self._build_graph(ctx)

        initial_state: SwarmState = {
            "run_id": active_run_id,
            "tenant_id": active_tenant,
            "telemetry_report": report.model_dump(mode="json"),
            "baseline_violations": [],
            "critic_retries": 0,
            "critic_catches": 0,
            "critic_passed": False,
            "critic_feedback": [],
            "blocked_injections": [],
            "trace_events": [],
            "llm_modes": [],
            "inject_bad_first_draft": inject_bad_first_draft,
            "use_live_stores": use_live_stores,
        }

        checkpointer_backend = "memory"
        saver_cm: Any = nullcontext(MemorySaver())
        if self._use_postgres_checkpointer and use_live_stores:
            try:
                saver_cm = PostgresSaver.from_conn_string(
                    self._settings.postgres_dsn
                )
                checkpointer_backend = "postgres"
            except Exception as exc:
                logger.warning("postgres_checkpointer_fallback", error=str(exc))
                saver_cm = nullcontext(MemorySaver())
                checkpointer_backend = "memory"

        with traced_span(
            "swarm.diagnose",
            span_kind="CHAIN",
            attributes={
                ATTR_SESSION_ID: active_run_id,
                "spark.app_id": report.application.app_id,
                "spark.job_id": report.job_id or "",
                "checkpointer": checkpointer_backend,
            },
            input_value=format_evidence_summary(report),
        ) as root_span:
            try:
                with saver_cm as checkpointer:
                    if hasattr(checkpointer, "setup"):
                        checkpointer.setup()
                    compiled = builder.compile(checkpointer=checkpointer)
                    final_state = compiled.invoke(
                        initial_state,
                        config={"configurable": {"thread_id": active_run_id}},
                    )
            except Exception as exc:
                if checkpointer_backend == "postgres":
                    logger.warning(
                        "postgres_checkpoint_invoke_fallback", error=str(exc)
                    )
                    checkpointer_backend = "memory"
                    compiled = builder.compile(checkpointer=MemorySaver())
                    final_state = compiled.invoke(
                        initial_state,
                        config={"configurable": {"thread_id": active_run_id}},
                    )
                else:
                    raise

            diagnosis = DiagnosisReport.model_validate(
                final_state["verified_diagnosis"]
            )
            traces = [
                AgentTraceEvent.model_validate(ev)
                for ev in (final_state.get("trace_events") or [])
            ]
            root_span.set_attribute(ATTR_OUTPUT_VALUE, diagnosis.summary[:1000])
            root_span.set_attribute("swarm.verified", diagnosis.verified)
            root_span.set_attribute("swarm.cost_usd", budget.spent_usd)

        return SwarmExecutionResult(
            run_id=active_run_id,
            diagnosis=diagnosis,
            trace_events=traces,
            route=str(final_state.get("route", "full_swarm")),
            critic_retries=int(final_state.get("critic_retries", 0)),
            critic_catches=int(final_state.get("critic_catches", 0)),
            blocked_injections=list(
                final_state.get("blocked_injections") or []
            ),
            spent_usd=budget.spent_usd,
            total_tokens=budget.total_tokens,
            cache_hits=budget.cache_hits,
            steps_used=budget.steps_used,
            checkpointer_backend=checkpointer_backend,
            llm_modes=tuple(final_state.get("llm_modes") or ()),
        )
