"""Structured logging setup with secret/credential redaction for Optz-Spark."""

from __future__ import annotations

import logging
import re
from collections.abc import MutableMapping
from typing import Any

import structlog

_SENSITIVE_KEY_RE = re.compile(
    r"(authorization|password|passwd|pwd|api[_-]?key|secret|token|cookie|"
    r"credential|private[_-]?key)",
    re.IGNORECASE,
)

_BEARER_VALUE_RE = re.compile(r"(?i)\b(?:Bearer|Basic)\s+[A-Za-z0-9\-._~+/]+=*")


def _redact_value(value: Any) -> Any:
    """Recursively redact sensitive dict keys and Bearer credentials."""
    if isinstance(value, dict):
        redacted: dict[Any, Any] = {}
        for k, v in value.items():
            if _SENSITIVE_KEY_RE.search(str(k)):
                redacted[k] = "<REDACTED>"
            else:
                redacted[k] = _redact_value(v)
        return redacted
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    if isinstance(value, str) and _BEARER_VALUE_RE.search(value):
        return _BEARER_VALUE_RE.sub("Bearer <REDACTED>", value)
    return value


def redact_sensitive_fields(
    _logger: Any,
    _method_name: str,
    event_dict: MutableMapping[str, Any],
) -> MutableMapping[str, Any]:
    """Structlog processor that redacts secrets, passwords, and tokens."""
    for key in list(event_dict.keys()):
        if _SENSITIVE_KEY_RE.search(str(key)):
            event_dict[key] = "<REDACTED>"
        else:
            event_dict[key] = _redact_value(event_dict[key])
    return event_dict


def configure_logging(level: int = logging.INFO) -> None:
    """Configure structlog JSON/console logging with sensitive-field redaction.

    Args:
        level: Standard Python logging level threshold.
    """
    logging.basicConfig(format="%(message)s", level=level)
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            redact_sensitive_fields,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """Return a bound structlog logger for the given module name.

    Args:
        name: Logger namespace, typically ``__name__``.

    Returns:
        Configured structlog bound logger.
    """
    logger: structlog.stdlib.BoundLogger = structlog.get_logger(name)
    return logger
