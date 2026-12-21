"""Microsoft Presidio and regex PII/secret scrubber for Spark telemetry."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any, cast

import spacy
from presidio_analyzer import (
    AnalyzerEngine,
    Pattern,
    PatternRecognizer,
    RecognizerRegistry,
)
from presidio_analyzer.nlp_engine import SpacyNlpEngine
from presidio_analyzer.predefined_recognizers import (
    CreditCardRecognizer,
    IpRecognizer,
    PhoneRecognizer,
    UsSsnRecognizer,
)
from presidio_anonymizer import AnonymizerEngine
from presidio_anonymizer.entities import OperatorConfig

from optz_spark.contracts import ScrubAudit

SENSITIVE_CONFIG_KEY_RE = re.compile(
    r"(token|secret|password|passwd|pwd|api[_.-]?key|access[_.-]?key|"
    r"credential|private[_.-]?key|auth|bearer|session[_.-]?token|"
    r"canary\.secret)",
    re.IGNORECASE,
)

# Pre-filter allows skipping Presidio NER/regex work on clean numeric/short
# strings while preserving full coverage on any potential secret or PII token.
FAST_CANDIDATE_RE = re.compile(
    r"(@|AKIA|ASIA|password|passwd|pwd=|secret|token|bearer|jdbc:|"
    r"sk-[a-zA-Z0-9]|ghp_|://[^/\s]+:[^@\s]+@|\b\d{3}-\d{2}-\d{4}\b|"
    r"\b(?:\d{1,3}\.){3}\d{1,3}\b|\b(?:\d[ -]*?){13,16}\b|"
    r"\+?\d[\d\s().-]{8,}\d)",
    re.IGNORECASE,
)


class _BlankSpacyNlpEngine(SpacyNlpEngine):
    """Lightweight offline spaCy NLP engine using a blank English tokenizer.

    Presidio pattern recognizers require tokenization without downloading
    multi-hundred-megabyte external NER weights.
    """

    def __init__(self) -> None:
        super().__init__(models=[{"lang_code": "en", "model_name": "blank"}])

    def load(self) -> None:
        """Load an in-memory blank English spaCy pipeline."""
        self.nlp = cast(Any, {"en": spacy.blank("en")})


def _build_custom_recognizers() -> list[PatternRecognizer]:
    """Construct domain-specific secret and PII Presidio recognizers."""
    return [
        PatternRecognizer(
            supported_entity="EMAIL_ADDRESS",
            patterns=[
                Pattern(
                    name="rfc_email_address",
                    regex=r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",
                    score=0.9,
                )
            ],
        ),
        PatternRecognizer(
            supported_entity="AWS_ACCESS_KEY",
            patterns=[
                Pattern(
                    name="aws_access_key_id",
                    regex=r"\b(?:AKIA|ASIA|ABIA|ACCA)[0-9A-Z]{16}\b",
                    score=0.95,
                )
            ],
        ),
        PatternRecognizer(
            supported_entity="SECRET_CREDENTIAL",
            patterns=[
                Pattern(
                    name="kv_secret_assignment",
                    regex=(
                        r"(?i)\b(?:password|passwd|pwd|secret|api[_-]?key|"
                        r"access[_-]?key|secret[_-]?key|token|auth[_-]?token)"
                        r"\s*[:=]\s*['\"]?([^\s'\",;)}]{4,})['\"]?"
                    ),
                    score=0.9,
                ),
                Pattern(
                    name="uri_embedded_credentials",
                    regex=r"(?i)(?:jdbc:[a-z0-9:]+://|[a-z]+://)[^/\s:@]+:[^@\s/]+@",
                    score=0.95,
                ),
                Pattern(
                    name="bearer_or_jwt_token",
                    regex=(
                        r"(?i)\bBearer\s+[A-Za-z0-9\-._~+/]+=*|"
                        r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"
                    ),
                    score=0.95,
                ),
                Pattern(
                    name="openai_or_github_key",
                    regex=r"\b(?:sk-[A-Za-z0-9_-]{12,}|ghp_[A-Za-z0-9]{20,})\b",
                    score=0.95,
                ),
            ],
        ),
    ]


class TelemetryScrubber:
    """Scrubs secrets, credentials, and PII from Spark event-log strings."""

    def __init__(self) -> None:
        """Initialize Microsoft Presidio analyzer and anonymizer engines."""
        nlp_engine = _BlankSpacyNlpEngine()
        nlp_engine.load()
        registry = RecognizerRegistry(supported_languages=["en"])
        registry.add_recognizer(IpRecognizer())
        registry.add_recognizer(PhoneRecognizer())
        registry.add_recognizer(CreditCardRecognizer())
        registry.add_recognizer(UsSsnRecognizer())
        for recognizer in _build_custom_recognizers():
            registry.add_recognizer(recognizer)

        self._analyzer = AnalyzerEngine(
            registry=registry,
            nlp_engine=nlp_engine,
            supported_languages=["en"],
        )
        self._anonymizer: Any = cast(Any, AnonymizerEngine)()
        self._operators: dict[str, OperatorConfig] = {
            "DEFAULT": OperatorConfig("replace", {"new_value": "<REDACTED>"}),
            "AWS_ACCESS_KEY": OperatorConfig(
                "replace", {"new_value": "<REDACTED_AWS_KEY>"}
            ),
            "SECRET_CREDENTIAL": OperatorConfig(
                "replace", {"new_value": "<REDACTED_SECRET>"}
            ),
            "EMAIL_ADDRESS": OperatorConfig(
                "replace", {"new_value": "<REDACTED_EMAIL>"}
            ),
            "IP_ADDRESS": OperatorConfig(
                "replace", {"new_value": "<REDACTED_IP>"}
            ),
            "PHONE_NUMBER": OperatorConfig(
                "replace", {"new_value": "<REDACTED_PHONE>"}
            ),
            "US_SSN": OperatorConfig(
                "replace", {"new_value": "<REDACTED_SSN>"}
            ),
            "CREDIT_CARD": OperatorConfig(
                "replace", {"new_value": "<REDACTED_CARD>"}
            ),
        }
        self._entity_counts: Counter[str] = Counter()
        self._redacted_config_keys = 0

    def scrub_text(self, text: str) -> str:
        """Redact PII and secret tokens from arbitrary text via Presidio.

        Args:
            text: Raw event-log text, SQL plan string, or stack trace.

        Returns:
            Sanitized string with sensitive spans replaced.
        """
        if not text or not FAST_CANDIDATE_RE.search(text):
            return text

        results = self._analyzer.analyze(text=text, language="en")
        if not results:
            return text

        for res in results:
            self._entity_counts[res.entity_type] += 1

        anonymized = self._anonymizer.anonymize(
            text=text,
            analyzer_results=cast(Any, results),
            operators=self._operators,
        )
        scrubbed: str = anonymized.text
        return scrubbed

    def scrub_config(self, key: str, value: str) -> tuple[str, bool]:
        """Scrub a Spark/Hadoop configuration key-value pair.

        Args:
            key: Configuration property name.
            value: Raw configuration property value.

        Returns:
            Tuple of ``(scrubbed_value, was_redacted)``.
        """
        if SENSITIVE_CONFIG_KEY_RE.search(key):
            self._redacted_config_keys += 1
            self._entity_counts["SENSITIVE_CONFIG_KEY"] += 1
            return ("<REDACTED_CONFIG>", True)

        scrubbed = self.scrub_text(value)
        was_redacted = scrubbed != value
        if was_redacted:
            self._redacted_config_keys += 1
        return (scrubbed, was_redacted)

    def build_audit(self) -> ScrubAudit:
        """Return cumulative redaction counts captured by this scrubber.

        Returns:
            ScrubAudit summary model.
        """
        return ScrubAudit(
            total_redactions=sum(self._entity_counts.values()),
            redacted_config_keys=self._redacted_config_keys,
            entity_counts=dict(self._entity_counts),
        )
