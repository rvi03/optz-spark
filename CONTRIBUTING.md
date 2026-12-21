# Contributing to Optz-Spark

We welcome contributions to Optz-Spark, including bug fixes, new Apache Spark
3.5 ontology rules, telemetry diagnostics, evaluation cases, and documentation
improvements.

## Development Setup

1. Install prerequisites: Docker Compose v2, Python 3.12 via
   [`uv`](https://docs.astral.sh/uv/), and Node.js 20+.
2. Sync Python and frontend dependencies:

```bash
make install
make frontend-install
```

3. Copy `.env.example` to `.env` if running services manually, or run
   `make local` to initialize the local stack.

## Pull Request Checklist

Keep pull requests focused on a single logical change. Before submitting a PR,
verify that every automated check passes locally at `$0.00` LLM cost:

```bash
make lint
make typecheck
make test-unit
make eval
make frontend-lint
make frontend-typecheck
make frontend-build
```

If your change modifies the LinkML ontology in `ontology/`, also run:

```bash
make ontology-validate
```

## Coding Standards

- **Python**: Follow Ruff formatting (80-character line limit) and strict `mypy`
  typing across `backend/src/optz_spark/`. Add docstrings to public functions
  and classes.
- **TypeScript / Frontend**: Pass `eslint --max-warnings=0` and `tsc --noEmit`.
- **Security and Guardrails**: Never bypass read-only SQL/Cypher checks, PII
  redaction, or LLM budget circuit breakers. Add unit tests for every new rule,
  guardrail, or API endpoint.
- **Zero Secrets**: Never commit `.env` files, real API keys, or private Spark
  event logs. Use synthetic workloads and mock/VCR fixtures in tests.

## Code Review Process

All submissions, including submissions by project maintainers, require review
via GitHub pull requests. CI checks defined in `.github/workflows/ci.yml` must
pass before merge.

## Community Guidelines

This project adheres to the [Code of Conduct](CODE_OF_CONDUCT.md). By
participating, you agree to uphold these standards.
