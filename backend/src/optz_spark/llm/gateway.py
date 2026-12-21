"""Cost-guarded LiteLLM gateway with Redis cache and zero-cost mock/VCR mode."""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import httpx
import redis

from optz_spark.config import Settings, get_settings
from optz_spark.logging_utils import get_logger
from optz_spark.observability.metrics import METRICS
from optz_spark.observability.tracing import (
    ATTR_LLM_COMPLETION_TOKENS,
    ATTR_LLM_MODEL,
    ATTR_LLM_PROMPT_TOKENS,
    ATTR_LLM_TOTAL_TOKENS,
    ATTR_OUTPUT_VALUE,
    inject_trace_headers,
    traced_span,
)

logger = get_logger(__name__)

ModelTier = Literal["fast", "reasoning"]

# Per-1M-token USD pricing table for cost guardrails.
_MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "gpt-4.1-nano": (0.10, 0.40),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4o-mini": (0.15, 0.60),
}


class BudgetExceededError(RuntimeError):
    """Raised when a run exceeds cost, token, or step circuit breakers."""


class LiveLLMUnavailableError(RuntimeError):
    """Raised in live LLM mode when LiteLLM or OpenAI is unreachable."""


@dataclass
class RunBudgetTracker:
    """Mutable per-run cost, token, and step circuit-breaker ledger."""

    run_id: str
    max_cost_usd: float = 0.05
    max_tokens: int = 15000
    max_steps: int = 8
    spent_usd: float = 0.0
    total_tokens: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    steps_used: int = 0
    cache_hits: int = 0
    llm_calls: int = 0
    model_usage: dict[str, int] = field(default_factory=dict)

    def check_before_step(self, next_steps: int = 1) -> None:
        """Verify circuit breakers before invoking an agent step or LLM call.

        Args:
            next_steps: Step increment being requested.

        Raises:
            BudgetExceededError: If any hard limit would be breached.
        """
        if self.spent_usd >= self.max_cost_usd:
            raise BudgetExceededError(
                f"Run {self.run_id} hit cost cap: "
                f"${self.spent_usd:.5f} >= ${self.max_cost_usd:.5f}"
            )
        if self.total_tokens >= self.max_tokens:
            raise BudgetExceededError(
                f"Run {self.run_id} hit token cap: "
                f"{self.total_tokens} >= {self.max_tokens}"
            )
        if self.steps_used + next_steps > self.max_steps:
            raise BudgetExceededError(
                f"Run {self.run_id} hit step cap: "
                f"{self.steps_used + next_steps} > {self.max_steps}"
            )

    def record_step(self) -> None:
        """Increment executed agent step count with hard cap check."""
        self.check_before_step(1)
        self.steps_used += 1

    def record_llm_usage(
        self,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        cost_usd: float,
        cached: bool = False,
    ) -> None:
        """Record LLM token and USD consumption and enforce post-call caps.

        Args:
            model: Model identifier invoked.
            prompt_tokens: Input prompt tokens.
            completion_tokens: Output completion tokens.
            cost_usd: Actual or estimated USD cost (0.0 on cache hit/mock).
            cached: Whether served from exact Redis cache or VCR fixture.

        Raises:
            BudgetExceededError: If cumulative usage exceeds hard run caps.
        """
        self.llm_calls += 1
        if cached:
            self.cache_hits += 1
        self.prompt_tokens += max(prompt_tokens, 0)
        self.completion_tokens += max(completion_tokens, 0)
        self.total_tokens += max(prompt_tokens, 0) + max(completion_tokens, 0)
        self.spent_usd = round(self.spent_usd + max(cost_usd, 0.0), 6)
        self.model_usage[model] = self.model_usage.get(model, 0) + 1

        if self.spent_usd > self.max_cost_usd:
            raise BudgetExceededError(
                f"Run {self.run_id} exceeded cost cap: "
                f"${self.spent_usd:.5f} > ${self.max_cost_usd:.5f}"
            )
        if self.total_tokens > self.max_tokens:
            raise BudgetExceededError(
                f"Run {self.run_id} exceeded token cap: "
                f"{self.total_tokens} > {self.max_tokens}"
            )


@dataclass(frozen=True)
class LLMResponse:
    """Structured response returned by GuardedLLMGateway."""

    content: str
    model: str
    tier: ModelTier
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    cached: bool
    mode: str
    latency_ms: float


def estimate_cost_usd(
    model: str, prompt_tokens: int, completion_tokens: int
) -> float:
    """Estimate USD cost for a model call from published token rates.

    Args:
        model: Model name (e.g. ``gpt-4.1-nano`` or ``gpt-4.1-mini``).
        prompt_tokens: Input token count.
        completion_tokens: Output token count.

    Returns:
        Estimated USD cost rounded to 6 decimal places.
    """
    in_rate, out_rate = _MODEL_PRICING_PER_1M.get(model, (0.40, 1.60))
    cost = (prompt_tokens / 1_000_000.0) * in_rate + (
        completion_tokens / 1_000_000.0
    ) * out_rate
    return round(cost, 6)


def _approx_tokens(text: str) -> int:
    """Fast deterministic token approximation (~4 chars/token)."""
    return max(1, len(text) // 4)


def _cache_key(
    model: str,
    system_prompt: str,
    user_prompt: str,
    temperature: float,
    response_format_json: bool,
) -> str:
    """Compute stable SHA-256 cache key for exact-match Redis caching."""
    payload = json.dumps(
        {
            "m": model,
            "s": system_prompt,
            "u": user_prompt,
            "t": round(temperature, 3),
            "j": response_format_json,
        },
        sort_keys=True,
    )
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return f"optz:llm:v1:{digest}"


class GuardedLLMGateway:
    """Tiered LiteLLM gateway enforcing OpenAI spend caps, Redis cache & VCR."""

    def __init__(
        self,
        settings: Settings | None = None,
        redis_client: redis.Redis[str] | None = None,
        vcr_cassette_path: Path | None = None,
    ) -> None:
        """Initialize the guarded LLM gateway.

        Args:
            settings: Optional Settings override.
            redis_client: Optional injected Redis/Valkey client.
            vcr_cassette_path: Optional JSON VCR cassette path for replay.
        """
        self._settings = settings or get_settings()
        self._redis = redis_client
        self._redis_checked = redis_client is not None
        self._http_client: httpx.Client | None = None
        self._vcr_path = vcr_cassette_path
        self._vcr_cache: dict[str, str] = {}
        if vcr_cassette_path and vcr_cassette_path.exists():
            raw = json.loads(vcr_cassette_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self._vcr_cache = {str(k): str(v) for k, v in raw.items()}

    def _get_http_client(self) -> httpx.Client:
        """Lazily create a pooled HTTPX client with explicit timeouts."""
        if self._http_client is None:
            timeout = httpx.Timeout(
                timeout=self._settings.litellm_timeout_seconds,
                connect=5.0,
            )
            self._http_client = httpx.Client(timeout=timeout)
        return self._http_client

    def close(self) -> None:
        """Release HTTPX and Valkey/Redis client resources cleanly."""
        if self._http_client is not None:
            try:
                self._http_client.close()
            except Exception as exc:
                logger.warning("litellm_http_close_failed", error=str(exc))
            self._http_client = None
        if self._redis is not None:
            try:
                self._redis.close()
            except Exception as exc:
                logger.warning("litellm_redis_close_failed", error=str(exc))
            self._redis = None

    def _get_redis(self) -> redis.Redis[str] | None:
        """Lazily connect to Valkey/Redis for exact response caching."""
        if not self._redis_checked:
            self._redis_checked = True
            try:
                client: redis.Redis[str] = redis.from_url(
                    self._settings.redis_url,
                    decode_responses=True,
                    socket_connect_timeout=1.5,
                    socket_timeout=1.5,
                )
                client.ping()
                self._redis = client
            except Exception:
                self._redis = None
        return self._redis

    def resolve_model(self, tier: ModelTier) -> str:
        """Map logical model tier to configured cost-optimized OpenAI model.

        Args:
            tier: ``fast`` (``gpt-4.1-nano``) or ``reasoning``
                (``gpt-4.1-mini``).

        Returns:
            Configured model identifier.
        """
        if tier == "fast":
            return self._settings.llm_fast_model
        return self._settings.llm_reasoning_model

    def complete(
        self,
        *,
        tier: ModelTier,
        system_prompt: str,
        user_prompt: str,
        budget: RunBudgetTracker,
        temperature: float = 0.0,
        max_tokens: int = 800,
        response_format_json: bool = False,
        mock_fallback_content: str | None = None,
        prompt_cache_key: str | None = None,
    ) -> LLMResponse:
        """Execute a budgeted, cached, and traced chat completion.

        Args:
            tier: ``fast`` or ``reasoning`` model tier.
            system_prompt: Stable prefix-cacheable system instruction.
            user_prompt: Compact telemetry/evidence prompt (zero raw logs).
            budget: Active RunBudgetTracker enforcing cost/token/step caps.
            temperature: Sampling temperature (default 0.0 for determinism).
            max_tokens: Max completion tokens requested.
            response_format_json: Request JSON object output when True.
            mock_fallback_content: Deterministic content returned in zero-cost
                mock mode.
            prompt_cache_key: Optional stable prefix-cache identifier.

        Returns:
            LLMResponse containing content, token usage, cost, and cache status.
        """
        budget.check_before_step(0)
        model = self.resolve_model(tier)
        key = _cache_key(
            model=model,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=temperature,
            response_format_json=response_format_json,
        )
        t0 = time.perf_counter()

        with traced_span(
            span_name=f"llm.{tier}.{model}",
            span_kind="LLM",
            attributes={
                ATTR_LLM_MODEL: model,
                "llm.tier": tier,
                "run.id": budget.run_id,
            },
            input_value=user_prompt[:1000],
        ) as span:
            # 1. Zero-cost VCR cassette hit
            if key in self._vcr_cache:
                content = self._vcr_cache[key]
                latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                p_tok = _approx_tokens(system_prompt + user_prompt)
                c_tok = _approx_tokens(content)
                budget.record_llm_usage(
                    model=model,
                    prompt_tokens=p_tok,
                    completion_tokens=c_tok,
                    cost_usd=0.0,
                    cached=True,
                )
                span.set_attribute("llm.cache_hit", True)
                span.set_attribute(ATTR_LLM_PROMPT_TOKENS, p_tok)
                span.set_attribute(ATTR_LLM_COMPLETION_TOKENS, c_tok)
                span.set_attribute(ATTR_LLM_TOTAL_TOKENS, p_tok + c_tok)
                span.set_attribute(ATTR_OUTPUT_VALUE, content[:1000])
                return LLMResponse(
                    content=content,
                    model=model,
                    tier=tier,
                    prompt_tokens=p_tok,
                    completion_tokens=c_tok,
                    cost_usd=0.0,
                    cached=True,
                    mode="vcr",
                    latency_ms=latency_ms,
                )

            # 2. Exact Redis/Valkey cache hit ($0.00 spend)
            r_client = self._get_redis()
            if r_client is not None:
                try:
                    cached_raw = r_client.get(key)
                    if cached_raw is not None:
                        cached_obj = json.loads(cached_raw)
                        content = str(cached_obj["content"])
                        p_tok = int(cached_obj.get("prompt_tokens", 0))
                        c_tok = int(cached_obj.get("completion_tokens", 0))
                        latency_ms = round(
                            (time.perf_counter() - t0) * 1000.0, 2
                        )
                        budget.record_llm_usage(
                            model=model,
                            prompt_tokens=p_tok,
                            completion_tokens=c_tok,
                            cost_usd=0.0,
                            cached=True,
                        )
                        span.set_attribute("llm.cache_hit", True)
                        span.set_attribute(ATTR_LLM_PROMPT_TOKENS, p_tok)
                        span.set_attribute(ATTR_LLM_COMPLETION_TOKENS, c_tok)
                        span.set_attribute(ATTR_LLM_TOTAL_TOKENS, p_tok + c_tok)
                        span.set_attribute(ATTR_OUTPUT_VALUE, content[:1000])
                        return LLMResponse(
                            content=content,
                            model=model,
                            tier=tier,
                            prompt_tokens=p_tok,
                            completion_tokens=c_tok,
                            cost_usd=0.0,
                            cached=True,
                            mode="redis_cache",
                            latency_ms=latency_ms,
                        )
                except Exception as exc:
                    logger.warning("redis_cache_read_failed", error=str(exc))

            # 3. Zero-spend mock mode (default in CI & when API key is mock)
            if self._settings.effective_llm_mode == "mock":
                content = (
                    mock_fallback_content
                    if mock_fallback_content is not None
                    else json.dumps(
                        {
                            "status": "mock_grounded",
                            "model": model,
                            "tier": tier,
                        }
                    )
                )
                p_tok = _approx_tokens(system_prompt + user_prompt)
                c_tok = _approx_tokens(content)
                latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                budget.record_llm_usage(
                    model=model,
                    prompt_tokens=p_tok,
                    completion_tokens=c_tok,
                    cost_usd=0.0,
                    cached=False,
                )
                span.set_attribute("llm.mode", "mock")
                span.set_attribute(ATTR_LLM_PROMPT_TOKENS, p_tok)
                span.set_attribute(ATTR_LLM_COMPLETION_TOKENS, c_tok)
                span.set_attribute(ATTR_LLM_TOTAL_TOKENS, p_tok + c_tok)
                span.set_attribute(ATTR_OUTPUT_VALUE, content[:1000])
                return LLMResponse(
                    content=content,
                    model=model,
                    tier=tier,
                    prompt_tokens=p_tok,
                    completion_tokens=c_tok,
                    cost_usd=0.0,
                    cached=False,
                    mode="mock",
                    latency_ms=latency_ms,
                )

            # 4. Live LiteLLM proxy call with strict budget cap
            est_prompt = _approx_tokens(system_prompt + user_prompt)
            est_worst = estimate_cost_usd(model, est_prompt, max_tokens)
            if budget.spent_usd + est_worst > budget.max_cost_usd:
                raise BudgetExceededError(
                    f"Projected call cost (${est_worst:.5f}) would exceed "
                    f"remaining run budget (${budget.max_cost_usd:.5f})."
                )

            req_body: dict[str, Any] = {
                "model": model,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            }
            if response_format_json:
                req_body["response_format"] = {"type": "json_object"}
            if prompt_cache_key:
                req_body["extra_body"] = {"prompt_cache_key": prompt_cache_key}

            url = (
                f"{self._settings.litellm_url.rstrip('/')}/v1/chat/completions"
            )
            headers = inject_trace_headers(
                {
                    "Authorization": (
                        f"Bearer {self._settings.litellm_master_key}"
                    ),
                    "Content-Type": "application/json",
                }
            )
            try:
                resp = self._get_http_client().post(
                    url,
                    json=req_body,
                    headers=headers,
                )
                resp.raise_for_status()
                body = resp.json()
            except (httpx.HTTPError, ValueError) as exc:
                logger.error(
                    "litellm_live_call_failed",
                    model=model,
                    tier=tier,
                    error=str(exc),
                )
                raise LiveLLMUnavailableError(
                    f"Live LiteLLM request failed for model '{model}': {exc}"
                ) from exc

            choices = body.get("choices") or []
            if not choices or not choices[0].get("message", {}).get("content"):
                raise LiveLLMUnavailableError(
                    f"LiteLLM returned empty completion for model '{model}'."
                )
            content = str(choices[0]["message"]["content"])
            usage = body.get("usage") or {}
            p_tok = int(
                usage.get(
                    "prompt_tokens",
                    _approx_tokens(system_prompt + user_prompt),
                )
            )
            c_tok = int(usage.get("completion_tokens", _approx_tokens(content)))
            cost_header = resp.headers.get("x-litellm-response-cost")
            cost_usd = (
                float(cost_header)
                if cost_header is not None
                else estimate_cost_usd(model, p_tok, c_tok)
            )
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            budget.record_llm_usage(
                model=model,
                prompt_tokens=p_tok,
                completion_tokens=c_tok,
                cost_usd=cost_usd,
                cached=False,
            )
            METRICS.record_llm_usage(
                model=model,
                tier=tier,
                prompt_tokens=p_tok,
                completion_tokens=c_tok,
                cost_usd=cost_usd,
            )

            if r_client is not None:
                try:
                    r_client.setex(
                        key,
                        self._settings.redis_cache_ttl_seconds,
                        json.dumps(
                            {
                                "content": content,
                                "prompt_tokens": p_tok,
                                "completion_tokens": c_tok,
                            }
                        ),
                    )
                except Exception as exc:
                    logger.warning("redis_cache_write_failed", error=str(exc))

            span.set_attribute("llm.mode", "live")
            span.set_attribute("llm.cost_usd", cost_usd)
            span.set_attribute(ATTR_LLM_PROMPT_TOKENS, p_tok)
            span.set_attribute(ATTR_LLM_COMPLETION_TOKENS, c_tok)
            span.set_attribute(ATTR_LLM_TOTAL_TOKENS, p_tok + c_tok)
            span.set_attribute(ATTR_OUTPUT_VALUE, content[:1000])
            return LLMResponse(
                content=content,
                model=model,
                tier=tier,
                prompt_tokens=p_tok,
                completion_tokens=c_tok,
                cost_usd=cost_usd,
                cached=False,
                mode="live",
                latency_ms=latency_ms,
            )
