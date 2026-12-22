.PHONY: install up down ps health lint format typecheck test test-unit \
	test-integration ontology-validate ontology-load rag-ingest spark-run-all \
	api worker local public stop eval eval-live benchmark benchmark-live \
	mcp-telemetry mcp-ontology \
	mcp-memory mcp-docs frontend-install frontend-dev frontend-lint \
	frontend-typecheck frontend-test frontend-build

UV ?= uv
WORKERS ?= 1
DOMAIN ?=
TUNNEL_TOKEN ?=

install:
	$(UV) sync --python 3.12 --extra dev --extra evals

up:
	docker compose up -d --build

down:
	docker compose down

ps:
	docker compose ps

health:
	$(UV) run python -m optz_spark.cli health

lint:
	$(UV) run ruff check backend/src evals spark-jobs tests
	$(UV) run ruff format --check backend/src evals spark-jobs tests

format:
	$(UV) run ruff format backend/src evals spark-jobs tests

typecheck:
	$(UV) run mypy backend/src/optz_spark

test:
	$(UV) run pytest

test-unit:
	$(UV) run pytest -m "not integration"

test-integration:
	$(UV) run pytest -m integration

ontology-validate:
	$(UV) run python -m optz_spark.cli ontology-validate

ontology-load:
	$(UV) run python -m optz_spark.cli ontology-load

rag-ingest:
	$(UV) run python -m optz_spark.cli rag-ingest

spark-run-all:
	$(UV) run python -m optz_spark.cli spark-run-all

api:
	$(UV) run uvicorn optz_spark.api.app:get_asgi_app --factory --host 127.0.0.1 --port 8000

worker:
	$(UV) run celery -A optz_spark.worker.celery_app:celery_app worker --loglevel=info --concurrency=1

local:
	./scripts/deploy.sh --workers $(WORKERS)

public:
	./scripts/deploy.sh --public --workers $(WORKERS)$(if $(DOMAIN), --domain $(DOMAIN))$(if $(TUNNEL_TOKEN), --tunnel-token $(TUNNEL_TOKEN))

stop:
	./scripts/stop.sh

eval:
	$(UV) run python evals/run_evals.py --mode ci

eval-live:
	$(UV) run python evals/run_evals.py --mode live --live-stores

benchmark:
	$(UV) run python scripts/benchmark_workloads.py --mode auto

benchmark-live:
	$(UV) run python scripts/benchmark_workloads.py --mode live

mcp-telemetry:
	$(UV) run python -m optz_spark.mcp.telemetry_mcp

mcp-ontology:
	$(UV) run python -m optz_spark.mcp.ontology_mcp

mcp-memory:
	$(UV) run python -m optz_spark.mcp.memory_mcp

mcp-docs:
	$(UV) run python -m optz_spark.mcp.spark_docs_mcp

frontend-install:
	npm install --prefix frontend

frontend-dev:
	npm run dev --prefix frontend

frontend-lint:
	npm run lint --prefix frontend

frontend-typecheck:
	npm run typecheck --prefix frontend

frontend-test:
	npm test --prefix frontend

frontend-build:
	npm run build --prefix frontend
