# Optz-Spark Frontend

Static single-page Next.js (TypeScript) application for triggering Apache Spark
3.5 workloads, streaming live multi-agent diagnoses over SSE, inspecting
strictly read-only architecture components, and reviewing 8-layer evaluation
scorecards.

## Prerequisites

- Node.js 22+ and npm 10+
- Running Optz-Spark FastAPI backend (`http://127.0.0.1:8000`)

## Configuration

Copy `.env.example` to `.env.local` if overriding defaults:

```bash
cp frontend/.env.example frontend/.env.local
```

| Variable | Default | Description |
| --- | --- | --- |
| `NEXT_PUBLIC_API_BASE_URL` | `http://127.0.0.1:8000` | Optz-Spark FastAPI base URL |
| `NEXT_PUBLIC_PHOENIX_URL` | `http://127.0.0.1:6006` | Arize Phoenix trace UI URL |
| `NEXT_PUBLIC_AUTH_MODE` | `local_dev` | `local_dev` (JWT login) or `cognito_oidc` |
| `NEXT_PUBLIC_OIDC_AUTHORITY` | *(empty)* | Amazon Cognito OIDC issuer URL |
| `NEXT_PUBLIC_OIDC_CLIENT_ID` | *(empty)* | Amazon Cognito app client ID |

## Commands

```bash
npm install --prefix frontend
npm run lint --prefix frontend
npm run typecheck --prefix frontend
npm run build --prefix frontend
npm run dev --prefix frontend
```

Static export artifacts are written to `frontend/out/` for direct S3 +
CloudFront OAC hosting or local static serving.

## Views

- `/login/` — Username + password sign-in (no MFA) with optional Cognito OIDC
- `/` — Jobs & Runs dashboard with 4-KPI strip, curated Spark 3.5 catalog, and
  one-click **Run & Diagnose**
- `/run/?id=<run_id>` — Live SSE progress stepper, Diagnosis & Fix with **Apply
  Patch & Re-Run** speedup strip, Telemetry & SQL DAG (React Flow + ECharts),
  and Read-Only Agent Trace
- `/architecture/` — Strictly read-only 5-stage Architecture Explorer (DuckDB,
  LinkML/PySHACL Neo4j graph, Graphiti Bi-Temporal Memory, Qdrant Hybrid RAG,
  and LangGraph Swarm)
- `/evals/` — Strictly read-only 8-Layer Radial Instrument Dials, Golden Spark
  3.5 dataset table, and Arize Phoenix link
- Global **Ask AI** slide-over drawer (`Cmd+K`) and Dark / Pure-White Light
  mode toggle (`L`)
