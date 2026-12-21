"""Observability and lightweight OpenTelemetry span tracing exports."""

from optz_spark.observability.tracing import (
    ATTR_INPUT_VALUE,
    ATTR_LLM_COMPLETION_TOKENS,
    ATTR_LLM_MODEL,
    ATTR_LLM_PROMPT_TOKENS,
    ATTR_LLM_TOTAL_TOKENS,
    ATTR_OUTPUT_VALUE,
    ATTR_SESSION_ID,
    ATTR_SPAN_KIND,
    ATTR_TOOL_NAME,
    BoundedMemorySpanExporter,
    clear_recorded_spans,
    configure_tracing,
    flush_tracing,
    get_recorded_spans,
    get_tracer,
    traced_span,
)

__all__ = [
    "ATTR_INPUT_VALUE",
    "ATTR_LLM_COMPLETION_TOKENS",
    "ATTR_LLM_MODEL",
    "ATTR_LLM_PROMPT_TOKENS",
    "ATTR_LLM_TOTAL_TOKENS",
    "ATTR_OUTPUT_VALUE",
    "ATTR_SESSION_ID",
    "ATTR_SPAN_KIND",
    "ATTR_TOOL_NAME",
    "BoundedMemorySpanExporter",
    "clear_recorded_spans",
    "configure_tracing",
    "flush_tracing",
    "get_recorded_spans",
    "get_tracer",
    "traced_span",
]
