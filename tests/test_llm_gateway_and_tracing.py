"""Unit tests for LLM cost guardrails, Redis/VCR caching, and OTel spans."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
    InMemorySpanExporter,
)

from optz_spark.config import Settings
from optz_spark.llm.gateway import (
    BudgetExceededError,
    GuardedLLMGateway,
    RunBudgetTracker,
    _cache_key,
    estimate_cost_usd,
)
from optz_spark.observability.tracing import (
    ATTR_LLM_MODEL,
    ATTR_SPAN_KIND,
    configure_tracing,
    traced_span,
)


class _FakeRedis:
    """Minimal in-memory Redis double for unit-testing exact LLM caching."""

    def __init__(self) -> None:
        self._store: dict[str, str] = {}

    def ping(self) -> bool:
        return True

    def get(self, key: str) -> str | None:
        return self._store.get(key)

    def setex(self, key: str, ttl: int, value: str) -> bool:
        _ = ttl
        self._store[key] = value
        return True


def test_tiered_model_resolution_and_budget_circuit_breakers() -> None:
    cfg = Settings(
        llm_mode="mock",
        llm_fast_model="gpt-4.1-nano",
        llm_reasoning_model="gpt-4.1-mini",
        max_cost_per_run_usd=0.05,
        max_tokens_per_run=500,
        max_agent_steps=2,
    )
    gw = GuardedLLMGateway(settings=cfg)
    assert gw.resolve_model("fast") == "gpt-4.1-nano"
    assert gw.resolve_model("reasoning") == "gpt-4.1-mini"
    assert estimate_cost_usd("gpt-4.1-nano", 1000, 500) < 0.001

    budget = RunBudgetTracker(
        run_id="r-cap", max_cost_usd=0.05, max_tokens=500, max_steps=2
    )
    budget.record_step()
    budget.record_step()
    with pytest.raises(BudgetExceededError):
        budget.record_step()

    cost_budget = RunBudgetTracker(
        run_id="r-cost", max_cost_usd=0.05, max_tokens=15000, max_steps=8
    )
    with pytest.raises(BudgetExceededError):
        cost_budget.record_llm_usage(
            model="gpt-4.1-mini",
            prompt_tokens=1000,
            completion_tokens=1000,
            cost_usd=0.06,
        )


def test_vcr_cassette_and_redis_cache_serve_at_zero_spend(
    tmp_path: Path,
) -> None:
    cfg = Settings(llm_mode="mock", tracing_enabled=False)
    key = _cache_key(
        model="gpt-4.1-nano",
        system_prompt="sys",
        user_prompt="usr",
        temperature=0.0,
        response_format_json=True,
    )
    cassette = tmp_path / "vcr.json"
    cassette.write_text(
        json.dumps({key: '{"route": "full_swarm"}'}), encoding="utf-8"
    )

    gw = GuardedLLMGateway(settings=cfg, vcr_cassette_path=cassette)
    budget = RunBudgetTracker(run_id="r-vcr")
    resp = gw.complete(
        tier="fast",
        system_prompt="sys",
        user_prompt="usr",
        budget=budget,
        response_format_json=True,
    )
    assert resp.mode == "vcr"
    assert resp.cached is True
    assert resp.cost_usd == 0.0
    assert budget.cache_hits == 1

    fake_redis: Any = _FakeRedis()
    fake_redis.setex(
        key,
        3600,
        json.dumps(
            {
                "content": '{"route": "fast_check"}',
                "prompt_tokens": 20,
                "completion_tokens": 10,
            }
        ),
    )
    gw_redis = GuardedLLMGateway(settings=cfg, redis_client=fake_redis)
    budget_r = RunBudgetTracker(run_id="r-redis")
    resp_r = gw_redis.complete(
        tier="fast",
        system_prompt="sys",
        user_prompt="usr",
        budget=budget_r,
        response_format_json=True,
    )
    assert resp_r.mode == "redis_cache"
    assert resp_r.cached is True
    assert resp_r.cost_usd == 0.0


def test_openinference_spans_recorded_in_memory_observability() -> None:
    exporter = InMemorySpanExporter()
    cfg = Settings(llm_mode="mock", tracing_enabled=True)
    configure_tracing(settings=cfg, exporter=exporter, force=True)

    gw = GuardedLLMGateway(settings=cfg)
    budget = RunBudgetTracker(run_id="r-trace")
    with traced_span("swarm.unit_test", span_kind="CHAIN"):
        gw.complete(
            tier="reasoning",
            system_prompt="sys",
            user_prompt="analyze skew",
            budget=budget,
            mock_fallback_content='{"summary": "grounded"}',
        )

    spans = exporter.get_finished_spans()
    names = {s.name for s in spans}
    assert "swarm.unit_test" in names
    llm_spans = [s for s in spans if s.name.startswith("llm.reasoning.")]
    assert len(llm_spans) == 1
    attrs = llm_spans[0].attributes or {}
    assert attrs.get(ATTR_SPAN_KIND) == "LLM"
    assert attrs.get(ATTR_LLM_MODEL) == "gpt-4.1-mini"
