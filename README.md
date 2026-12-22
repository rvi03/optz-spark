# Optz-Spark

Optz-Spark is an open-source optimization platform for Apache Spark 3.5. It
combines deterministic event-log telemetry in DuckDB, formal configuration
verification with LinkML and PySHACL, read-only FastMCP tool servers, and a
bounded multi-agent LangGraph Critic pipeline to diagnose Spark bottlenecks and
produce validated configuration patches with measurable speedups.

## Demo

![Optz-Spark demo](assets/demo.gif)

*Recorded against the six synthetic Apache Spark 3.5 workloads in `spark-jobs/`.
See [assets/README.md](assets/README.md) for recording instructions.*

## Overview

Generic LLM assistants struggle with Apache Spark tuning: they burn tokens on
raw gigabyte event logs, hallucinate deprecated or invalid Spark keys, violate
cross-property invariants, and lack before-and-after verification. Optz-Spark
addresses these failure modes with four architectural guarantees:

- **Deterministic telemetry first**: Event logs are redacted for PII and secrets
  with Presidio, normalized into 10 Parquet tables (152 columns), and evaluated
  in DuckDB via 14 deterministic SQL rules before any LLM is invoked.
- **Zero-cost bypass for healthy runs**: When DuckDB and PySHACL detect zero
  bottlenecks, spills, failures, or config violations, the worker skips
  LangGraph completely (`$0.00` LLM spend).
- **Formal ontology and SHACL verification**: Every proposed patch is checked
  against a Spark 3.5 LinkML/PySHACL ontology (66 canonical config keys, 16
  `DEPENDS_ON` rules, and 15 `CONFLICTS_WITH` invariants) before approval.
- **Bounded agentic workflow**: Diagnosis runs as a fixed sequential pipeline
  paired with an evaluator-optimizer Critic loop (`<= 2` retries), hard-capped
  at `$0.05`, `20,000` tokens, and `10` steps per run.

## Architecture

Optz-Spark separates deterministic execution and telemetry from bounded AI
synthesis. Clean runs exit at the `$0` pre-swarm gate; runs with detected
bottlenecks enter a PostgreSQL-checkpointed LangGraph pipeline with live SSE
streaming and read-only FastMCP tool access. Interactive OSS and AWS blueprints
are available in the console under `/architecture`.

## Core Components

| Component | Stack | Responsibility |
| --- | --- | --- |
| Telemetry Engine | Presidio, PyArrow, DuckDB (`10` tables, `14` SQL rules) | Scrubs PII/secrets and computes stage quantiles, skew ratios, spills, and worker CPU/memory utilization |
| Spark 3.5 Ontology | LinkML, PySHACL, Neo4j (`66` configs, `16` deps, `15` conflicts) | Enforces canonical Spark 3.5 config keys, rejects deprecated settings, and traces causal root-cause paths |
| Hybrid Docs RAG | Qdrant (`BAAI/bge-base-en-v1.5`, `Qdrant/bm25`, RRF, reranker) | Grounds recommendations in verbatim excerpts from `11` official Apache Spark 3.5 documentation pages |
| Bi-Temporal Memory | Graphiti on Neo4j, PostgreSQL playbooks | Stores tenant-isolated baseline-vs-patched history and reusable verified patches |
| Multi-Agent Diagnosis | LangGraph `StateGraph`, `PostgresSaver`, LiteLLM | Synthesizes root causes, config diffs, and code rewrites verified by deterministic and LLM Critic layers |
| Guarded Ask AI | `6` input shields, query rewriter, CRAG, `4` output shields | Answers run, job, or fleet questions while refusing off-topic, mutating, abusive, or injected prompts at `$0` |
| Read-Only FastMCP | `4` FastMCP servers (`telemetry`, `ontology`, `memory`, `spark-docs`) | Exposes typed, strictly read-only tool contracts for internal agents and external MCP clients |
| Evaluation Suite | Pydantic Evals, OpenTelemetry (`26` cases, `8` domains, `128` checks) | Verifies root-cause F1, SHACL compliance, citation grounding, real MCP/write-interception probes, and cost SLAs in CI |

## Workloads

Six self-contained PySpark 3.5 workloads in `spark-jobs/` reproduce common
production bottlenecks with paired baseline and patched configurations:

| Workload | Domain | Target Rules | Remediation Focus |
| --- | --- | --- | --- |
| `job-skew-issue` | E-commerce marketplace settlement | `DR-01` | AQE skew join splitting and pre-aggregation before join |
| `job-memory-spill` | Retail banking transaction risk | `DR-02`, `DR-08` | AQE partition sizing, unified memory tuning, `zstd` codec |
| `job-missed-broadcast` | Global freight and logistics | `DR-06`, `DR-03` | Aligned static/AQE broadcast thresholds and local shuffle reader |
| `job-small-files` | Healthcare insurance claims | `DR-10`, `DR-04` | `maxPartitionBytes` / `openCostInBytes` bin-packing and AQE coalesce |
| `job-python-udf` | Travel booking dynamic pricing | `DR-12` | Arrow-optimized Python UDFs and Kryo serialization |
| `job-cache-pressure` | Retail omnichannel inventory | `DR-13`, `DR-03` | Reduced `storageFraction`, Kryo serializer, serialized caching |

### Reproducible Benchmarks

Run baseline-vs-patched benchmarks across all six workloads and regenerate
[data/benchmarks/BENCHMARKS.md](data/benchmarks/BENCHMARKS.md) and
[data/benchmarks/latest_benchmarks.json](data/benchmarks/latest_benchmarks.json):

```bash
make benchmark          # Auto mode (live Docker Spark if running, else DuckDB Parquet replay)
make benchmark-live     # Force live baseline + patched runs on Docker Spark 3.5
```

## Getting Started

### Prerequisites

- Docker with Docker Compose v2 (minimum 8 GB RAM for 1 Spark worker; 12 GB+ for 2 workers)
- Python 3.12 managed via [`uv`](https://docs.astral.sh/uv/)
- Node.js 20+ (auto-installed on Ubuntu Linux by `scripts/deploy.sh`)

### Run Locally

Start all backing containers, apply PostgreSQL migrations, seed Neo4j and
Qdrant, build the static frontend, and launch FastAPI and Celery on
`http://127.0.0.1:8000`:

```bash
make local
```

Publish over HTTPS via Cloudflare Tunnel without opening inbound ports:

```bash
make public
```

Optional overrides for two Spark workers or a named tunnel:

```bash
make public WORKERS=2
make public DOMAIN=optz.yourdomain.com TUNNEL_TOKEN=<token>
```

Stop all application processes and Docker containers while preserving volumes:

```bash
make stop
```

By default, `LLM_MODE=mock` runs the full stack at `$0.00` LLM spend. To enable
live tiered synthesis (`gpt-4.1-nano` and `gpt-4.1-mini`), set `OPENAI_API_KEY`
and `LLM_MODE=live` in `.env`. See [docs/deploy.md](docs/deploy.md) for Oracle
Always Free and Hetzner VM deployment instructions.

## Testing and Verification

All CI gates run at `$0.00` LLM cost in mock mode (defined in
[.github/workflows/ci.yml](.github/workflows/ci.yml)):

```bash
make lint               # Ruff lint and format checks
make typecheck          # Strict mypy static type checking
make test-unit          # Unit and contract test suite
make eval               # 8-domain, 26-case, 128-check Golden Spark 3.5 CI eval gate
make benchmark          # Reproducible baseline-vs-patched workload benchmark report
make frontend-lint      # ESLint (--max-warnings=0)
make frontend-typecheck # TypeScript strict typecheck (tsc --noEmit)
make frontend-build     # Static Next.js production export
```

Optional live LLM judge evaluation (hard-capped at `MAX_EVAL_COST_USD=0.25`):

```bash
make eval-live
```

### Standalone FastMCP Servers

Each read-only FastMCP tool server can be run independently:

```bash
make mcp-telemetry
make mcp-ontology
make mcp-memory
make mcp-docs
```

## Security and Cost Controls

| Control | Implementation | Enforced Limit / Behavior |
| --- | --- | --- |
| Run Budget Circuit Breaker | `RunBudgetTracker` (`llm/gateway.py`) | `$0.05` max USD, `20,000` max tokens, `10` max steps per run |
| Exact Response Cache | SHA-256 keyed Valkey cache (`optz:llm:v1:*`) | `24h` TTL (`$0.00` on cache hits) |
| PII and Secret Redaction | Presidio and regex scrubber (`telemetry/scrubber.py`) | Redacts AWS keys, JDBC URLs, emails, and tokens before storage and LLM prompts |
| Read-Only Query Guards | `assert_read_only_sql`, `assert_read_only_cypher` | Rejects DDL/DML mutations; enforces DuckDB `lock_configuration=true` |
| Fail-Closed Production Config | `Settings.validate_production_security()` | Blocks wildcard CORS/hosts, weak JWT secrets, and default credentials outside `local` |
| API and SSE Hardening | JWT + JTI revocation, rate limiter, single-use SSE tickets | Per-route rate limits and `30s` single-use SSE stream tickets |

## Repository Layout

```text
assets/                  README demo GIF and recording guide
backend/src/optz_spark/  Core Python packages (agents, api, auth, contracts, db,
                         evals, llm, mcp, memory, observability, ontology, rag,
                         storage, telemetry, worker)
backend/migrations/      Alembic PostgreSQL schema migrations
docker/                  Spark 3.5 runtime Dockerfile, LiteLLM, and SeaweedFS configs
docs/                    VM deployment guide (docs/deploy.md)
evals/                   Golden Spark 3.5 benchmark dataset and evaluation runner
frontend/                Static Next.js 15 (TypeScript) console served by FastAPI
ontology/                LinkML Spark 3.5 schema, instances, and SHACL shapes
scripts/                 Unified macOS/Linux deploy.sh, stop.sh, and seed script
spark-jobs/              Six PySpark 3.5 workloads and baseline/patched presets
tests/                   Unit, contract, security, eval, and live integration tests
```

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for development setup, pull request
requirements, and review guidelines. All participants are expected to follow
our [Code of Conduct](CODE_OF_CONDUCT.md).

## Security

To report a security vulnerability privately, follow the process in
[SECURITY.md](SECURITY.md).

## License

Optz-Spark is licensed under the [Apache License, Version 2.0](LICENSE).
