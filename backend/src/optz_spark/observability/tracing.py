"""Lightweight OpenTelemetry tracing with bounded in-memory span capture."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from threading import Lock
from typing import Any

from opentelemetry import context as otel_context
from opentelemetry import propagate, trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
    OTLPSpanExporter,
)
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SimpleSpanProcessor,
    SpanExporter,
    SpanExportResult,
)
from opentelemetry.trace import Span, Status, StatusCode, Tracer

from optz_spark.config import Settings, get_settings
from optz_spark.logging_utils import get_logger

logger = get_logger(__name__)

_PROVIDER: TracerProvider | None = None
_MEMORY_EXPORTER: BoundedMemorySpanExporter | None = None

# OpenInference semantic convention attribute keys for agent and LLM spans.
ATTR_SPAN_KIND = "openinference.span.kind"
ATTR_INPUT_VALUE = "input.value"
ATTR_OUTPUT_VALUE = "output.value"
ATTR_LLM_MODEL = "llm.model_name"
ATTR_LLM_PROMPT_TOKENS = "llm.token_count.prompt"
ATTR_LLM_COMPLETION_TOKENS = "llm.token_count.completion"
ATTR_LLM_TOTAL_TOKENS = "llm.token_count.total"
ATTR_TOOL_NAME = "tool.name"
ATTR_SESSION_ID = "session.id"


class BoundedMemorySpanExporter(SpanExporter):
    """Thread-safe bounded ring-buffer exporter for zero-container tracing."""

    def __init__(self, maxlen: int = 2000) -> None:
        """Initialize the ring buffer.

        Args:
            maxlen: Maximum number of finished spans retained in memory.
        """
        self._spans: deque[ReadableSpan] = deque(maxlen=maxlen)
        self._lock = Lock()

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        """Append completed spans to the bounded ring buffer."""
        with self._lock:
            self._spans.extend(spans)
        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        """No-op shutdown preserving buffered spans for inspection."""
        return None

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        """Return immediately because spans are stored synchronously."""
        _ = timeout_millis
        return True

    def get_finished_spans(self) -> tuple[ReadableSpan, ...]:
        """Return an immutable snapshot of buffered spans."""
        with self._lock:
            return tuple(self._spans)

    def clear(self) -> None:
        """Remove all buffered spans."""
        with self._lock:
            self._spans.clear()


def configure_tracing(
    settings: Settings | None = None,
    exporter: SpanExporter | None = None,
    service_name: str = "optz-spark-backend",
    force: bool = False,
) -> TracerProvider:
    """Configure OpenTelemetry tracing with in-memory capture and optional OTLP.

    Args:
        settings: Optional runtime settings override.
        exporter: Optional custom SpanExporter (e.g. InMemorySpanExporter for
            deterministic unit tests).
        service_name: Logical OTel resource service name.
        force: Replace an already-initialized provider when True.

    Returns:
        Configured OpenTelemetry TracerProvider.
    """
    global _PROVIDER, _MEMORY_EXPORTER
    if _PROVIDER is not None and not force:
        return _PROVIDER

    cfg = settings or get_settings()
    resource = Resource.create(
        {
            "service.name": service_name,
            "openinference.project.name": "optz-spark",
            "spark.target_version": "3.5",
        }
    )
    provider = TracerProvider(resource=resource)

    if exporter is not None:
        provider.add_span_processor(SimpleSpanProcessor(exporter))
        _MEMORY_EXPORTER = None
    elif cfg.tracing_enabled:
        mem_exporter = BoundedMemorySpanExporter()
        provider.add_span_processor(SimpleSpanProcessor(mem_exporter))
        _MEMORY_EXPORTER = mem_exporter
        if cfg.otel_otlp_endpoint.strip():
            otlp_exporter = OTLPSpanExporter(
                endpoint=cfg.otel_otlp_endpoint.strip(),
                timeout=5,
            )
            provider.add_span_processor(BatchSpanProcessor(otlp_exporter))
            logger.info(
                "otel_otlp_tracing_configured",
                endpoint=cfg.otel_otlp_endpoint.strip(),
                service=service_name,
            )
        else:
            logger.info(
                "otel_in_memory_tracing_configured",
                service=service_name,
            )

    trace.set_tracer_provider(provider)
    _PROVIDER = provider
    return provider


def get_recorded_spans() -> tuple[ReadableSpan, ...]:
    """Return buffered OpenTelemetry spans captured in-process.

    Returns:
        Tuple of finished ReadableSpan instances.
    """
    if _MEMORY_EXPORTER is None:
        return ()
    return _MEMORY_EXPORTER.get_finished_spans()


def clear_recorded_spans() -> None:
    """Clear the in-process OpenTelemetry span buffer."""
    if _MEMORY_EXPORTER is not None:
        _MEMORY_EXPORTER.clear()


def get_tracer(name: str = "optz_spark") -> Tracer:
    """Return an OpenTelemetry tracer bound to the active provider.

    Args:
        name: Instrumentation scope name.

    Returns:
        OpenTelemetry Tracer instance.
    """
    if _PROVIDER is None:
        configure_tracing()
    assert _PROVIDER is not None
    return _PROVIDER.get_tracer(name)


@contextmanager
def traced_span(
    span_name: str,
    span_kind: str = "CHAIN",
    attributes: dict[str, Any] | None = None,
    input_value: str | None = None,
) -> Iterator[Span]:
    """Open an OpenInference-annotated span for lightweight observability.

    Args:
        span_name: Human-readable span identifier.
        span_kind: OpenInference kind (``CHAIN``, ``AGENT``, ``TOOL``,
            ``RETRIEVER``, ``LLM``).
        attributes: Optional scalar span attributes.
        input_value: Optional compact input summary (already scrubbed).

    Yields:
        Active OpenTelemetry Span.
    """
    tracer = get_tracer("optz_spark")
    with tracer.start_as_current_span(span_name) as span:
        span.set_attribute(ATTR_SPAN_KIND, span_kind)
        if input_value is not None:
            span.set_attribute(ATTR_INPUT_VALUE, input_value[:2000])
        if attributes:
            for key, val in attributes.items():
                if isinstance(val, (str, bool, int, float)):
                    span.set_attribute(key, val)
                elif val is not None:
                    span.set_attribute(key, str(val))
        try:
            yield span
        except Exception as exc:
            span.record_exception(exc)
            span.set_status(Status(StatusCode.ERROR, str(exc)))
            raise


def flush_tracing(timeout_millis: int = 3000) -> bool:
    """Force-flush pending spans on the active TracerProvider.

    Args:
        timeout_millis: Maximum wait time in milliseconds.

    Returns:
        True if all spans flushed cleanly.
    """
    if _PROVIDER is None:
        return True
    return bool(_PROVIDER.force_flush(timeout_millis=timeout_millis))


def shutdown_tracing() -> None:
    """Flush and cleanly shut down the active OpenTelemetry TracerProvider."""
    global _PROVIDER, _MEMORY_EXPORTER
    if _PROVIDER is not None:
        try:
            _PROVIDER.force_flush(timeout_millis=3000)
            _PROVIDER.shutdown()
        except Exception as exc:
            logger.warning("tracing_shutdown_failed", error=str(exc))
        _PROVIDER = None
        _MEMORY_EXPORTER = None


def inject_trace_headers(
    carrier: dict[str, str] | None = None,
) -> dict[str, str]:
    """Inject W3C ``traceparent`` / ``tracestate`` headers from active context.

    Args:
        carrier: Optional existing header mapping to populate.

    Returns:
        Header mapping containing W3C trace propagation headers.
    """
    out: dict[str, str] = dict(carrier) if carrier is not None else {}
    propagate.inject(out)
    return out


@contextmanager
def use_extracted_trace_context(
    carrier: dict[str, str] | None,
) -> Iterator[None]:
    """Attach an extracted W3C ``traceparent`` context for a single operation.

    Args:
        carrier: Mapping containing optional ``traceparent`` / ``tracestate``.

    Yields:
        None while the extracted OpenTelemetry context is active.
    """
    if not carrier:
        yield
        return
    ctx = propagate.extract(carrier)
    token = otel_context.attach(ctx)
    try:
        yield
    finally:
        otel_context.detach(token)
