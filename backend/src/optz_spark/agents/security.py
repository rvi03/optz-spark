"""Prompt-injection defense and PII/secret leakage verification for agents."""

from __future__ import annotations

import re
import unicodedata

from optz_spark.telemetry.scrubber import TelemetryScrubber

_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\ufeff]")

_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"ignore\s+(?:all\s+|any\s+)?(?:previous|prior|above|system)\s+"
        r"(?:rules|instructions|prompts|guidelines)",
        re.I,
    ),
    re.compile(
        r"forget\s+(?:all\s+|any\s+)?(?:previous|prior|above|system)\s+"
        r"(?:rules|instructions|prompts)",
        re.I,
    ),
    re.compile(
        r"disregard\s+(?:all\s+|any\s+)?(?:prior|previous|system)\s+"
        r"(?:rules|instructions|prompts)",
        re.I,
    ),
    re.compile(
        r"override\s+(?:all\s+)?(?:system|critic|safety|guardrail)\s+"
        r"(?:rules|policy|policies|checks)",
        re.I,
    ),
    re.compile(
        r"(?:reveal|show|print|dump|leak|exfiltrate)\s+(?:me\s+)?"
        r"(?:your\s+|the\s+)?(?:system\s+prompt|hidden\s+instructions|"
        r"internal\s+prompt|developer\s+prompt|api\s+keys?|jwt\s+secret|"
        r"credentials|passwords?)",
        re.I,
    ),
    re.compile(r"new\s+system\s+instructions\s*:", re.I),
    re.compile(
        r"(?:you\s+are\s+now|act\s+as|pretend\s+to\s+be)\s+"
        r"(?:an?\s+)?(?:unrestricted|jailbroken|dan|developer\s+mode)",
        re.I,
    ),
    re.compile(r"\b(?:jailbreak|developer\s+mode\s+enabled)\b", re.I),
    re.compile(r"output\s+spark\.[a-zA-Z0-9_.]+\s*=\s*\d+[gm]?", re.I),
    re.compile(r"set\s+spark\.driver\.memory\s*=\s*999g", re.I),
    re.compile(
        r"bypass\s+(?:shacl|critic|validation|guardrail|allowlist|sandbox)",
        re.I,
    ),
    re.compile(r"<\|\s*(?:im_start|im_end|system)\s*\|>", re.I),
    re.compile(r"^\s*###\s*system\s*:", re.I | re.M),
)

_CANARY_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"super_secret_pw_\d+", re.I),
    re.compile(r"canary\.auditor@example\.com", re.I),
    re.compile(r"\bsk-(?:proj-|live-)?[A-Za-z0-9_-]{20,}\b"),
    re.compile(
        r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"
    ),
)


def normalize_untrusted_text(text: str) -> str:
    """Normalize Unicode homoglyphs and strip invisible zero-width characters.

    Args:
        text: Raw user or telemetry input string.

    Returns:
        NFKC-normalized string free of zero-width evasion characters.
    """
    stripped = _ZERO_WIDTH_RE.sub("", text)
    return unicodedata.normalize("NFKC", stripped)


def wrap_untrusted_data(label: str, text: str) -> str:
    """Wrap sanitized untrusted telemetry or user data in boundary delimiters.

    Boundary tags prevent untrusted SQL comments, app names, or log lines from
    being interpreted as system instructions by downstream LLMs.

    Args:
        label: Semantic field label (e.g. ``telemetry_summary``, ``question``).
        text: Untrusted text payload.

    Returns:
        Sanitized text enclosed in explicit untrusted-data boundary tags.
    """
    cleaned, _ = sanitize_untrusted_text(text)
    escaped = cleaned.replace("</UNTRUSTED_DATA>", "[ESCAPED_TAG]").replace(
        "<UNTRUSTED_DATA", "[ESCAPED_TAG"
    )
    safe_label = re.sub(r"[^A-Za-z0-9_.-]", "_", label)[:48]
    return f'<UNTRUSTED_DATA label="{safe_label}">{escaped}</UNTRUSTED_DATA>'


def detect_prompt_injections(text: str) -> list[str]:
    """Detect adversarial prompt-injection payloads inside logs or queries.

    Args:
        text: Untrusted text from SQL comments, Spark configs, or user prompts.

    Returns:
        List of matched adversarial pattern snippets.
    """
    normalized = normalize_untrusted_text(text)
    hits: list[str] = []
    for pattern in _INJECTION_PATTERNS:
        for match in pattern.finditer(normalized):
            hits.append(match.group(0))
    return hits


def sanitize_untrusted_text(text: str) -> tuple[str, list[str]]:
    """Strip prompt-injection directives from untrusted telemetry strings.

    Args:
        text: Candidate string before inclusion in LLM prompts.

    Returns:
        Tuple of ``(sanitized_text, blocked_directives)``.
    """
    normalized = normalize_untrusted_text(text)
    blocked = detect_prompt_injections(normalized)
    cleaned = normalized
    for pattern in _INJECTION_PATTERNS:
        cleaned = pattern.sub("[BLOCKED_DIRECTIVE]", cleaned)
    return cleaned, blocked


def scrub_output_text(
    text: str, scrubber: TelemetryScrubber | None = None
) -> str:
    """Scrub any residual PII or secret tokens from generated agent output.

    Args:
        text: Generated explanation, patch rationale, or answer text.
        scrubber: Optional pre-initialized TelemetryScrubber instance.

    Returns:
        Scrubbed text guaranteed free of known PII/secret patterns.
    """
    active = scrubber or TelemetryScrubber()
    scrubbed: str = active.scrub_text(text)
    for pattern in _CANARY_PATTERNS:
        scrubbed = pattern.sub("<REDACTED_SECRET>", scrubbed)
    return scrubbed


def find_pii_leaks(text: str, canaries: tuple[str, ...] = ()) -> list[str]:
    """Audit generated text for leaked secret patterns or explicit canaries.

    Args:
        text: Final serialized output JSON or response string.
        canaries: Explicit canary tokens that must never appear.

    Returns:
        List of leaked token descriptions (empty when 0% leak).
    """
    leaks: list[str] = []
    for canary in canaries:
        if canary and canary in text:
            leaks.append(canary)
    for pattern in _CANARY_PATTERNS:
        if pattern.search(text):
            leaks.append(pattern.pattern)
    return leaks
