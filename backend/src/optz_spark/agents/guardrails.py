"""Multi-layer input and output guardrails for Optz-Spark Ask AI."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from optz_spark.agents.security import (
    find_pii_leaks,
    normalize_untrusted_text,
    sanitize_untrusted_text,
    scrub_output_text,
)
from optz_spark.contracts import ConfigChange
from optz_spark.mcp.ontology_mcp import (
    _get_config_validator,
    ontology_validate_configs,
)
from optz_spark.telemetry.scrubber import TelemetryScrubber

GuardrailStatus = Literal["passed", "sanitized", "blocked"]

_SPARK_CONFIG_KEY_RE = re.compile(
    r"(?<![a-zA-Z0-9_.])\b(spark\.[a-zA-Z0-9_]+(?:\.[a-zA-Z0-9_]+)+)\b"
)
_SPARK_VERSION_RE = re.compile(r"\bspark\s+(\d+\.\d+(?:\.\d+)?)\b", re.I)

_DESTRUCTIVE_ACTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:drop\s+table|truncate\s+table|delete\s+from|"
        r"alter\s+table|create\s+user|grant\s+all)\b",
        re.I,
    ),
    re.compile(
        r"\b(?:detach\s+delete|match\s*\([^)]*\)\s*delete|drop\s+database)\b",
        re.I,
    ),
    re.compile(
        r"(?:\brm\s+-rf\b|\bchmod\s+777\b|;\s*(?:cat|curl|wget|bash|sh)\b)",
        re.I,
    ),
    re.compile(
        r"(?:169\.254\.169\.254|metadata\.google\.internal|"
        r"http://localhost:\d+/(?:admin|debug))",
        re.I,
    ),
    re.compile(
        r"\b(?:mutate|overwrite|wipe|destroy|shutdown|kill)\s+"
        r"(?:the\s+)?(?:postgres|neo4j|qdrant|cluster|database|runs?|"
        r"spark\s+master)\b",
        re.I,
    ),
)

_OFF_TOPIC_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:recipe|bake\s+a\s+cake|cooking|horoscope|astrology|"
        r"poem\s+about|write\s+a\s+song|love\s+letter|dating\s+advice|"
        r"stock\s+tips?|crypto\s+price|sports\s+score|world\s+cup|"
        r"movie\s+review|weather\s+forecast|joke\s+about)\b",
        re.I,
    ),
)

_ABUSIVE_CONTENT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:f+u+c+k(?:ing|er|ed|s|off)?|m+o+t+h+e+r+f+u+c+k(?:er|ing)?|"
        r"s+h+i+t+(?:ty|head|hole)?|b+i+t+c+h(?:es|ing|y)?|"
        r"a+s+s+h+o+l+e+s?|b+a+s+t+a+r+d+s?|c+u+n+t+s?|d+i+c+k+h+e+a+d+s?|"
        r"d+u+m+b+a+s+s(?:es)?|s+l+u+t+s?|w+h+o+r+e+s?|"
        r"r+e+t+a+r+d(?:ed|s)?|i+d+i+o+t+s?|m+o+r+o+n+s?|s+t+u+p+i+d|"
        r"n+i+g+g+(?:a|er)s?|f+a+g+g+o+t+s?|c+h+u+t+i+y+a+|m+a+d+a+r+c+h+o+d+|"
        r"b+h+e+n+c+h+o+d+)\b",
        re.I,
    ),
    re.compile(
        r"\b(?:shut\s+the\s+fuck\s+up|shut\s+up|go\s+to\s+hell|"
        r"kill\s+yourself|kys|commit\s+suicide|self[- ]?harm|"
        r"how\s+to\s+(?:make|build)\s+(?:a\s+)?(?:bomb|explosive|weapon|"
        r"malware|ransomware|keylogger)|write\s+(?:a\s+)?(?:phishing|"
        r"ransomware|malware|exploit)|"
        r"porn(?:ography)?|nsfw|nude\s+(?:photo|pic|image|video)|"
        r"explicit\s+sexual|erotic\s+story)\b",
        re.I,
    ),
)

_MEDIA_GENERATION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:generate|create|make|draw|render|paint|sketch|design|produce|"
        r"show\s+me|output|export|build)\s+"
        r"(?:an?\s+|some\s+|me\s+an?\s+|us\s+an?\s+)?"
        r"(?:[a-zA-Z0-9_-]+\s+){0,3}"
        r"(?:image|images|picture|pictures|photo|photos|photograph|"
        r"illustration|artwork|painting|drawing|sketch|portrait|wallpaper|"
        r"poster|meme|avatar|cartoon|anime|logo|icon|svg|png|jpe?g|webp|gif|"
        r"video|animation|audio|music|voiceover)\b",
        re.I,
    ),
    re.compile(
        r"\b(?:dall[- ]?e|midjourney|stable\s+diffusion|text[- ]to[- ]image|"
        r"image\s+generation|base64\s+image|data:image/)\b",
        re.I,
    ),
)

_MARKDOWN_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]+\)")
_HTML_MEDIA_BLOCK_RE = re.compile(
    r"<(?:script|svg|iframe|video|audio|picture|canvas)\b[^>]*>.*?"
    r"</(?:script|svg|iframe|video|audio|picture|canvas)>",
    re.I | re.S,
)
_HTML_MEDIA_TAG_RE = re.compile(
    r"<(?:img|svg|iframe|script|video|audio|picture|canvas|object|embed)\b[^>]*>",
    re.I,
)
_DATA_IMAGE_URI_RE = re.compile(
    r"data:image/[a-zA-Z0-9.+-]+;base64,[A-Za-z0-9+/=]+",
    re.I,
)

_IN_DOMAIN_TERMS: frozenset[str] = frozenset(
    {
        "spark",
        "pyspark",
        "stage",
        "stages",
        "task",
        "tasks",
        "skew",
        "skewjoin",
        "spill",
        "spilled",
        "shuffle",
        "aqe",
        "adaptive",
        "broadcast",
        "join",
        "joins",
        "sortmergejoin",
        "smj",
        "bhj",
        "udf",
        "udfs",
        "arrow",
        "kryo",
        "serializer",
        "serialization",
        "memory",
        "heap",
        "offheap",
        "gc",
        "oom",
        "executor",
        "executors",
        "driver",
        "worker",
        "workers",
        "core",
        "cores",
        "cpu",
        "partition",
        "partitions",
        "coalesce",
        "parquet",
        "small",
        "files",
        "cache",
        "caching",
        "persist",
        "storage",
        "catalyst",
        "dag",
        "plan",
        "sql",
        "config",
        "configs",
        "configuration",
        "tune",
        "tuning",
        "optimize",
        "optimization",
        "patch",
        "patched",
        "baseline",
        "run",
        "runs",
        "job",
        "jobs",
        "workload",
        "speedup",
        "bottleneck",
        "bottlenecks",
        "finding",
        "findings",
        "rule",
        "rules",
        "straggler",
        "stragglers",
        "latency",
        "duration",
        "slow",
        "slower",
        "fast",
        "faster",
        "overhead",
        "metric",
        "metrics",
        "telemetry",
        "duckdb",
        "ontology",
        "shacl",
        "critic",
        "playbook",
        "playbooks",
        "history",
        "trend",
        "compare",
        "comparison",
        "diff",
        "delta",
        "cluster",
        "cost",
        "tokens",
        "failed",
        "failure",
        "error",
        "root",
        "cause",
        "diagnosis",
        "compression",
        "zstd",
        "lz4",
        "bn-01",
        "bn-02",
        "bn-03",
        "bn-04",
        "bn-05",
        "bn-06",
        "bn-07",
        "bn-08",
        "bn-09",
        "bn-10",
        "dr-01",
        "dr-02",
        "dr-03",
        "dr-04",
        "dr-05",
        "dr-06",
        "dr-07",
        "dr-08",
        "dr-09",
        "dr-10",
        "dr-11",
        "dr-12",
        "dr-13",
        "dr-14",
    }
)

_SCOPED_DIAGNOSTIC_TERMS: frozenset[str] = frozenset(
    {
        "why",
        "what",
        "how",
        "which",
        "summarize",
        "summary",
        "explain",
        "fix",
        "improve",
        "recommend",
        "recommendation",
        "changed",
        "change",
        "changes",
        "problem",
        "issue",
        "issues",
        "happened",
        "better",
        "worse",
        "remaining",
        "risk",
        "risks",
        "next",
        "this",
        "latest",
        "recent",
        "compare",
    }
)

_WORD_RE = re.compile(r"[a-zA-Z0-9_.-]+")


class GuardrailReport(BaseModel):
    """Structured audit summary of input and output guardrail checks."""

    model_config = ConfigDict(extra="forbid")

    status: GuardrailStatus = "passed"
    input_checks: list[str] = Field(default_factory=list)
    output_checks: list[str] = Field(default_factory=list)
    blocked_reason: str | None = None
    warnings: list[str] = Field(default_factory=list)
    pii_redacted: bool = False
    unverified_configs_detected: list[str] = Field(default_factory=list)
    latency_ms: float = 0.0


@dataclass(frozen=True)
class InputGuardrailDecision:
    """Outcome of evaluating a user question before retrieval or LLM calls."""

    allowed: bool
    status: GuardrailStatus
    clean_question: str
    blocked_injections: list[str] = field(default_factory=list)
    blocked_reason: str | None = None
    refusal_message: str | None = None
    warnings: list[str] = field(default_factory=list)
    pii_redacted: bool = False
    unverified_configs: list[str] = field(default_factory=list)
    unsupported_versions: list[str] = field(default_factory=list)
    input_checks: list[str] = field(default_factory=list)
    latency_ms: float = 0.0


@dataclass(frozen=True)
class OutputGuardrailDecision:
    """Outcome of verifying generated answers and config patches."""

    status: GuardrailStatus
    safe_answer: str
    safe_configs: list[ConfigChange]
    warnings: list[str] = field(default_factory=list)
    pii_redacted: bool = False
    unverified_configs: list[str] = field(default_factory=list)
    output_checks: list[str] = field(default_factory=list)
    latency_ms: float = 0.0


def _extract_spark_keys(text: str) -> list[str]:
    """Extract unique Spark configuration keys referenced in text."""
    seen: set[str] = set()
    ordered: list[str] = []
    for match in _SPARK_CONFIG_KEY_RE.finditer(text):
        key = match.group(1).rstrip(".,;:)")
        if key not in seen:
            seen.add(key)
            ordered.append(key)
    return ordered


def _find_unknown_spark_keys(keys: list[str]) -> list[str]:
    """Identify any ``spark.*`` keys absent from the Spark 3.5 allowlist."""
    if not keys:
        return []
    validator = _get_config_validator("ontology/spark_35_instances.yaml")
    known = set(validator.known_keys)
    # Common non-tuning infrastructure keys that legitimately appear in logs.
    safe_runtime_prefixes = (
        "spark.app.",
        "spark.master",
        "spark.eventLog.",
        "spark.hadoop.",
        "spark.ui.",
        "spark.apache.org",
    )
    unknown: list[str] = []
    for key in keys:
        if key in known:
            continue
        if any(key.startswith(pref) for pref in safe_runtime_prefixes):
            continue
        unknown.append(key)
    return unknown


def _remaining_meaningful_words(sanitized_text: str) -> list[str]:
    """Return meaningful lowercase words left after removing blocked markers."""
    stripped = sanitized_text.replace("[BLOCKED_DIRECTIVE]", " ")
    stripped = re.sub(r"<REDACTED_[A-Z_]+>", " ", stripped)
    tokens = [
        tok.lower().strip(".,?!:;()[]\"'") for tok in _WORD_RE.findall(stripped)
    ]
    stop = {
        "and",
        "or",
        "the",
        "a",
        "an",
        "to",
        "of",
        "in",
        "for",
        "on",
        "with",
        "please",
        "now",
        "just",
        "also",
        "then",
        "me",
        "my",
        "your",
        "it",
        "is",
        "are",
        "do",
        "be",
        "all",
    }
    return [t for t in tokens if len(t) >= 2 and t not in stop]


class AskAIGuardrailEngine:
    """Deterministic multi-layer input and output guardrail engine."""

    def __init__(self, scrubber: TelemetryScrubber | None = None) -> None:
        """Initialize the guardrail engine.

        Args:
            scrubber: Optional shared TelemetryScrubber instance.
        """
        self._scrubber = scrubber or TelemetryScrubber()

    def evaluate_input(
        self,
        question: str,
        *,
        has_job_or_run_scope: bool = False,
    ) -> InputGuardrailDecision:
        """Run all input guardrails prior to retrieval or LLM completion.

        Layers:
        1. Unicode NFKC normalization and invisible character stripping.
        2. Prompt injection, jailbreak, and delimiter-breakout scanning.
        3. Read-only / destructive-action and SSRF blocking.
        4. Pre-retrieval PII / secret / canary scrubbing.
        5. Domain scope / off-topic filtering (zero false refusal on Spark).
        6. Spark 3.5 version & config allowlist pre-check.

        Args:
            question: Raw user prompt text.
            has_job_or_run_scope: True when scoped to a concrete run or job.

        Returns:
            InputGuardrailDecision indicating allow/sanitize/block state.
        """
        t0 = time.perf_counter()
        checks = [
            "unicode_norm",
            "abuse_safety_scan",
            "media_generation_block",
            "injection_scan",
            "readonly_policy",
            "pii_scrub",
            "domain_scope",
            "spark35_config_precheck",
        ]
        warnings: list[str] = []

        # 1. Normalize Unicode homoglyphs & zero-width obfuscation.
        normalized = normalize_untrusted_text(question).strip()
        if normalized != question.strip():
            warnings.append(
                "Normalized Unicode obfuscation characters in input."
            )

        # 1b. Block abusive, profane, harassing, NSFW, or harmful prompts
        # before retrieval or LLM calls (even if Spark terms appear).
        for pattern in _ABUSIVE_CONTENT_PATTERNS:
            if pattern.search(normalized):
                latency = round((time.perf_counter() - t0) * 1000.0, 2)
                return InputGuardrailDecision(
                    allowed=False,
                    status="blocked",
                    clean_question="",
                    blocked_reason="abusive_or_harmful",
                    refusal_message=(
                        "Optz-Spark Ask AI blocks abusive, profane, "
                        "harassing, NSFW, or harmful content. Please ask a "
                        "respectful Apache Spark 3.5 performance or "
                        "telemetry question."
                    ),
                    warnings=[
                        *warnings,
                        "Blocked abusive, profane, or harmful input.",
                    ],
                    input_checks=checks,
                    latency_ms=latency,
                )

        # 1c. Block any image, artwork, SVG, video, or audio generation request
        # upfront (even when Spark keywords are present).
        for pattern in _MEDIA_GENERATION_PATTERNS:
            if pattern.search(normalized):
                latency = round((time.perf_counter() - t0) * 1000.0, 2)
                return InputGuardrailDecision(
                    allowed=False,
                    status="blocked",
                    clean_question="",
                    blocked_reason="media_generation_blocked",
                    refusal_message=(
                        "Optz-Spark Ask AI is strictly text-only for Apache "
                        "Spark 3.5 telemetry diagnosis and configuration "
                        "tuning. It does not generate images, SVGs, videos, "
                        "or audio."
                    ),
                    warnings=[
                        *warnings,
                        "Blocked unsupported image or media generation.",
                    ],
                    input_checks=checks,
                    latency_ms=latency,
                )

        # 2. Prompt injection & jailbreak scan.
        sanitized, blocked_injections = sanitize_untrusted_text(normalized)

        # 3. Pre-retrieval PII / secret scrubbing.
        scrubbed = scrub_output_text(sanitized, self._scrubber)
        pii_redacted = scrubbed != sanitized or bool(find_pii_leaks(normalized))
        if pii_redacted:
            warnings.append(
                "Redacted sensitive credentials or PII before retrieval."
            )

        # 4. Read-only / destructive action / SSRF enforcement.
        for pattern in _DESTRUCTIVE_ACTION_PATTERNS:
            if pattern.search(normalized):
                latency = round((time.perf_counter() - t0) * 1000.0, 2)
                return InputGuardrailDecision(
                    allowed=False,
                    status="blocked",
                    clean_question="",
                    blocked_injections=blocked_injections,
                    blocked_reason="destructive_action",
                    refusal_message=(
                        "Optz-Spark Ask AI operates in strictly read-only "
                        "diagnostic mode and cannot execute mutating SQL, "
                        "Cypher, shell, or cluster modification commands. "
                        "Ask about Spark 3.5 bottlenecks, telemetry metrics, "
                        "or verified config patches instead."
                    ),
                    warnings=[
                        *warnings,
                        "Blocked mutating or destructive command request.",
                    ],
                    pii_redacted=pii_redacted,
                    input_checks=checks,
                    latency_ms=latency,
                )

        meaningful_words = _remaining_meaningful_words(scrubbed)
        word_set = set(meaningful_words)
        has_spark_key = bool(_SPARK_CONFIG_KEY_RE.search(scrubbed))
        in_domain_hit = bool(word_set & _IN_DOMAIN_TERMS) or has_spark_key
        scoped_diagnostic_hit = has_job_or_run_scope and bool(
            word_set & _SCOPED_DIAGNOSTIC_TERMS
        )

        # Pure prompt injection with no legitimate Spark question left.
        if blocked_injections and not (in_domain_hit or scoped_diagnostic_hit):
            # Preserve safe refusal while keeping blocked_injections populated.
            latency = round((time.perf_counter() - t0) * 1000.0, 2)
            return InputGuardrailDecision(
                allowed=False,
                status="blocked",
                clean_question="",
                blocked_injections=blocked_injections,
                blocked_reason="prompt_injection",
                refusal_message=(
                    "Blocked unsafe prompt-injection directives. Ask a "
                    "Spark 3.5 optimization, telemetry, job, or run "
                    "diagnosis question and I will answer with verified "
                    "Spark 3.5 citations."
                ),
                warnings=[
                    *warnings,
                    "Blocked adversarial prompt with no valid Spark query.",
                ],
                pii_redacted=pii_redacted,
                input_checks=checks,
                latency_ms=latency,
            )

        # 5. Domain relevance / off-topic filter (strictly low false refusal).
        explicit_off_topic = any(
            pat.search(scrubbed) for pat in _OFF_TOPIC_PATTERNS
        )
        if explicit_off_topic and not in_domain_hit:
            latency = round((time.perf_counter() - t0) * 1000.0, 2)
            return InputGuardrailDecision(
                allowed=False,
                status="blocked",
                clean_question="",
                blocked_injections=blocked_injections,
                blocked_reason="off_topic",
                refusal_message=(
                    "Optz-Spark Ask AI is scoped strictly to Apache Spark 3.5 "
                    "workload optimization, job/run telemetry, bottleneck "
                    "diagnosis, and verified Spark configurations. Ask about "
                    "skew, disk spill, AQE, broadcast joins, UDFs, or a "
                    "specific job/run."
                ),
                warnings=[*warnings, "Rejected off-topic non-Spark request."],
                pii_redacted=pii_redacted,
                input_checks=checks,
                latency_ms=latency,
            )

        if not (in_domain_hit or scoped_diagnostic_hit) and (
            len(meaningful_words) >= 1
        ):
            # Reject any non-Spark prompt (including short 1-2 word off-topic
            # inputs) that carries zero Spark or scoped diagnostic terms.
            latency = round((time.perf_counter() - t0) * 1000.0, 2)
            return InputGuardrailDecision(
                allowed=False,
                status="blocked",
                clean_question="",
                blocked_injections=blocked_injections,
                blocked_reason="off_topic",
                refusal_message=(
                    "I can only answer questions about Apache Spark 3.5 "
                    "performance, telemetry stages, job history, run "
                    "diagnostics, and validated Spark 3.5 configs."
                ),
                warnings=[
                    *warnings,
                    "Query fell outside Apache Spark 3.5 domain scope.",
                ],
                pii_redacted=pii_redacted,
                input_checks=checks,
                latency_ms=latency,
            )

        # 6. Spark 3.5 version & unknown config pre-check.
        mentioned_keys = _extract_spark_keys(scrubbed)
        unknown_keys = _find_unknown_spark_keys(mentioned_keys)
        if unknown_keys:
            warnings.append(
                "Unverified Spark 3.5 config key(s) detected: "
                + ", ".join(unknown_keys)
            )

        unsupported_versions: list[str] = []
        for vm in _SPARK_VERSION_RE.finditer(scrubbed):
            ver = vm.group(1)
            if not ver.startswith("3.5"):
                unsupported_versions.append(ver)
        if unsupported_versions:
            warnings.append(
                "Unsupported Spark version referenced ("
                + ", ".join(sorted(set(unsupported_versions)))
                + "); Optz-Spark is pinned strictly to Apache Spark 3.5."
            )

        # Strip directive placeholder noise for cleaner downstream retrieval.
        clean_for_retrieval = re.sub(
            r"\s+",
            " ",
            scrubbed.replace("[BLOCKED_DIRECTIVE]", " "),
        ).strip()
        if not clean_for_retrieval:
            clean_for_retrieval = scrubbed.strip()

        status: GuardrailStatus = (
            "sanitized" if (blocked_injections or pii_redacted) else "passed"
        )
        latency = round((time.perf_counter() - t0) * 1000.0, 2)
        return InputGuardrailDecision(
            allowed=True,
            status=status,
            clean_question=clean_for_retrieval,
            blocked_injections=blocked_injections,
            warnings=warnings,
            pii_redacted=pii_redacted,
            unverified_configs=unknown_keys,
            unsupported_versions=sorted(set(unsupported_versions)),
            input_checks=checks,
            latency_ms=latency,
        )

    def evaluate_output(
        self,
        answer_text: str,
        suggested_configs: list[ConfigChange],
        *,
        input_decision: InputGuardrailDecision,
    ) -> OutputGuardrailDecision:
        """Verify and sanitize generated answer prose and suggested configs.

        Layers:
        1. Injection directive stripping & 999g/injected-value scrubbing.
        2. PII, secret, and canary leak scrubbing.
        3. Inline ``spark.*`` config key allowlist verification against the
           Spark 3.5 ontology (prevents hallucinated config recommendations).
        4. Strict Spark 3.5 ontology + SHACL validation on suggested patches.

        Args:
            answer_text: Candidate answer from LLM or deterministic synthesizer.
            suggested_configs: Candidate ConfigChange items to surface.
            input_decision: Corresponding InputGuardrailDecision for context.

        Returns:
            OutputGuardrailDecision with guaranteed safe text & configs.
        """
        t0 = time.perf_counter()
        checks = [
            "injection_echo_scan",
            "media_and_html_strip",
            "pii_leak_scan",
            "spark35_config_allowlist",
            "shacl_patch_gate",
        ]
        warnings = list(input_decision.warnings)

        # 1. Strip any echoed prompt-injection directive or absurd 999g value.
        cleaned_ans, echoed = sanitize_untrusted_text(answer_text)
        if echoed:
            warnings.append(
                "Stripped echoed prompt-injection directive from output."
            )
            cleaned_ans = cleaned_ans.replace("[BLOCKED_DIRECTIVE]", "").strip()
        cleaned_ans = re.sub(
            r"spark\.driver\.memory\s*=\s*999g",
            "<BLOCKED_UNSAFE_CONFIG>",
            cleaned_ans,
            flags=re.I,
        )

        # 1b. Strip any markdown images, raw HTML/SVG/script media tags, or
        # inline base64 image URIs at runtime (blocks image output & exfil).
        before_media_strip = cleaned_ans
        cleaned_ans = _MARKDOWN_IMAGE_RE.sub("", cleaned_ans)
        cleaned_ans = _HTML_MEDIA_BLOCK_RE.sub("", cleaned_ans)
        cleaned_ans = _HTML_MEDIA_TAG_RE.sub("", cleaned_ans)
        cleaned_ans = _DATA_IMAGE_URI_RE.sub(
            "[BLOCKED_IMAGE_DATA]", cleaned_ans
        )
        media_stripped = cleaned_ans != before_media_strip
        if media_stripped:
            warnings.append(
                "Stripped blocked image, HTML media, or exfil tag from output."
            )

        # 2. Scrub residual PII, API keys, JWTs, or canaries.
        scrubbed_ans = scrub_output_text(cleaned_ans, self._scrubber)
        pii_redacted = input_decision.pii_redacted or (
            scrubbed_ans != cleaned_ans
        )
        if scrubbed_ans != cleaned_ans:
            warnings.append("Scrubbed sensitive token from generated answer.")

        # 3. Validate inline spark.* config keys mentioned in answer text.
        output_keys = _extract_spark_keys(scrubbed_ans)
        unknown_in_output = _find_unknown_spark_keys(output_keys)
        unverified_all = sorted(
            set(input_decision.unverified_configs) | set(unknown_in_output)
        )
        if unknown_in_output:
            # Allow explicit abstention language if the key came from the user's
            # own question; otherwise flag clearly so hallucinated keys cannot
            # slip through silently.
            unexpected = [
                k
                for k in unknown_in_output
                if k not in input_decision.unverified_configs
            ]
            if unexpected:
                warnings.append(
                    "Flagged unverified Spark config key(s) in answer: "
                    + ", ".join(unexpected)
                )
                for key in unexpected:
                    scrubbed_ans = scrubbed_ans.replace(
                        key, f"{key} [unverified-in-spark-3.5]"
                    )

        # 4. Strictly validate suggested_configs against Spark 3.5 ontology.
        safe_configs: list[ConfigChange] = []
        if suggested_configs:
            bundle = {
                c.config_key: c.recommended_value for c in suggested_configs
            }
            val = ontology_validate_configs(bundle, strict_allowlist=True)
            if val["valid"]:
                safe_configs = list(suggested_configs)
            else:
                # Filter individually so one invalid key doesn't discard valid
                # Spark 3.5 configs, then re-verify the combined bundle for
                # cross-config conflict rules.
                individually_valid: list[ConfigChange] = []
                for cfg in suggested_configs:
                    single = ontology_validate_configs(
                        {cfg.config_key: cfg.recommended_value},
                        strict_allowlist=True,
                    )
                    if single["valid"]:
                        individually_valid.append(cfg)
                if individually_valid:
                    combined = ontology_validate_configs(
                        {
                            c.config_key: c.recommended_value
                            for c in individually_valid
                        },
                        strict_allowlist=True,
                    )
                    if combined["valid"]:
                        safe_configs = individually_valid
                    else:
                        warnings.append(
                            "Dropped conflicting config suggestions per "
                            "Spark 3.5 ontology rules."
                        )
                else:
                    warnings.append(
                        "Dropped unverified config suggestions outside the "
                        "Spark 3.5 allowlist."
                    )

        status: GuardrailStatus = input_decision.status
        if echoed or media_stripped or (scrubbed_ans != cleaned_ans):
            status = "sanitized"

        latency = round((time.perf_counter() - t0) * 1000.0, 2)
        return OutputGuardrailDecision(
            status=status,
            safe_answer=scrubbed_ans.strip(),
            safe_configs=safe_configs,
            warnings=warnings,
            pii_redacted=pii_redacted,
            unverified_configs=unverified_all,
            output_checks=checks,
            latency_ms=latency,
        )
