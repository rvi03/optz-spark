"""Unit tests for Microsoft Presidio and regex Spark telemetry scrubbing."""

from __future__ import annotations

from optz_spark.telemetry.scrubber import TelemetryScrubber


def test_scrubber_redacts_all_canaries_when_embedded_in_sql_or_logs() -> None:
    scrubber = TelemetryScrubber()
    raw = (
        "SELECT * FROM orders /* owner=canary.auditor@example.com "
        "aws=AKIAIOSFODNN7EXAMPLE "
        "conn=jdbc:postgresql://audit_user:super_secret_pw_99@db:5432/ledger "
        "auth=Bearer eyJhbGciOiJIUzI1NiJ9."
        "eyJzdWIiOiIxMjM0NTY3ODkwIn0.abc123def456 */"
    )

    scrubbed = scrubber.scrub_text(raw)
    audit = scrubber.build_audit()

    assert "AKIAIOSFODNN7EXAMPLE" not in scrubbed
    assert "super_secret_pw_99" not in scrubbed
    assert "canary.auditor@example.com" not in scrubbed
    assert "eyJhbGciOiJIUzI1NiJ9" not in scrubbed
    assert audit.total_redactions >= 4


def test_scrubber_redacts_sensitive_config_key_when_key_matches_policy() -> (
    None
):
    scrubber = TelemetryScrubber()

    val, redacted = scrubber.scrub_config(
        "spark.hadoop.fs.s3a.secret.key", "optz_local_secret"
    )

    assert redacted is True
    assert val == "<REDACTED_CONFIG>"
    assert scrubber.build_audit().redacted_config_keys == 1


def test_scrubber_preserves_safe_spark_configs_when_no_secrets_present() -> (
    None
):
    scrubber = TelemetryScrubber()

    val, redacted = scrubber.scrub_config(
        "spark.sql.adaptive.advisoryPartitionSizeInBytes", "64m"
    )

    assert redacted is False
    assert val == "64m"
    assert scrubber.build_audit().total_redactions == 0
