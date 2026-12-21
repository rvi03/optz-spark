# Security Policy

## Supported Versions

Security fixes are applied to the latest commit on the `main` branch.

| Branch / Version | Supported |
| --- | --- |
| `main` | Yes |

## Reporting a Vulnerability

Do **not** report security vulnerabilities through public GitHub issues,
discussions, or pull requests.

Instead, report vulnerabilities privately through GitHub's **Security
Advisories** ("Report a vulnerability" under the repository's **Security** tab).

Please include:

- A clear description of the vulnerability and affected component or endpoint.
- Minimal reproduction steps or a proof-of-concept request/payload.
- Potential impact (for example: auth bypass, SQL/Cypher injection, PII leak,
  or SSRF).
- Any suggested remediation, if known.

We aim to acknowledge reports within 3 business days and provide a remediation
timeline once the issue is reproduced.

## Security Architecture Summary

Optz-Spark enforces defense-in-depth controls by default:

- **Fail-closed production checks**: `Settings.validate_production_security()`
  refuses startup outside `APP_ENV=local` when wildcard CORS/hosts, weak JWT
  secrets, default demo credentials, or non-HTTPS OIDC endpoints are configured.
- **Read-only data boundaries**: All DuckDB SQL and Neo4j Cypher MCP tools
  enforce read-only guards (`assert_read_only_sql`, `assert_read_only_cypher`)
  and `lock_configuration=true`.
- **PII and secret scrubbing**: Presidio and regex scrubbers redact credentials,
  tokens, JDBC URLs, and PII before Parquet writes, LLM calls, and API outputs.
- **Bounded LLM spend**: `RunBudgetTracker` caps per-run cost (`$0.05`), tokens
  (`20,000`), and agent steps (`10`).
