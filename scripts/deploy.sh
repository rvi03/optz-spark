#!/usr/bin/env bash
set -euo pipefail

# Unified Optz-Spark deployment script for both local macOS and Linux VMs
# (Oracle Always Free / Hetzner). Uses one docker-compose.yml and serves both
# the static Next.js UI and FastAPI API from http://127.0.0.1:8000.

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
readonly REPO_ROOT
readonly COMPOSE_FILE="${REPO_ROOT}/docker-compose.yml"
readonly ENV_FILE="${REPO_ROOT}/.env"
readonly CACHE_DIR="${REPO_ROOT}/.cache"
readonly S3_CONFIG_FILE="${CACHE_DIR}/s3_config.json"
readonly LOG_DIR="${CACHE_DIR}/logs"
readonly PID_DIR="${CACHE_DIR}/pids"

OS_NAME="$(uname -s)"
readonly OS_NAME

PUBLIC_MODE="false"
DOMAIN=""
PUBLIC_URL=""
WORKERS=""
API_PORT=""
TUNNEL_TOKEN=""
OPENAI_KEY="sk-mock-disabled"
FORCE_ENV="false"
REBUILD="false"
RESEED="false"
SKIP_PACKAGES="false"
SKIP_BUILD="false"
SKIP_SEED="false"

usage() {
  cat <<'EOF'
Usage: ./scripts/deploy.sh [options]

Works identically on macOS (local) and Ubuntu Linux (Oracle / Hetzner VM).

Options:
  --public                  Start Cloudflare Tunnel and expose public HTTPS URL
  --workers <1|2>           Spark worker count (default: 1)
  --domain <hostname>       Custom public hostname (for named Cloudflare Tunnel)
  --tunnel-token <token>    Cloudflare Tunnel token (for named tunnel)
  --openai-key <key>        OpenAI API key (default: mock mode, $0 LLM spend)
  --force-env               Regenerate .env and SeaweedFS S3 credentials
  --rebuild                 Force uv sync, npm ci, and frontend build
  --reseed                  Force Neo4j ontology-load and Qdrant rag-ingest
  --skip-packages           Skip Linux apt/Docker/Node/uv/cloudflared install
  --skip-build              Skip uv sync and Next.js static frontend build
  --skip-seed               Skip Alembic migration, ontology-load, rag-ingest
  -h, --help                Show this help message
EOF
}

parse_args() {
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --public)
        PUBLIC_MODE="true"
        shift
        ;;
      --workers)
        WORKERS="${2:?--workers requires 1 or 2}"
        if [[ "${WORKERS}" != "1" && "${WORKERS}" != "2" ]]; then
          echo "Error: --workers must be 1 or 2." >&2
          exit 1
        fi
        shift 2
        ;;
      --domain)
        DOMAIN="${2:?--domain requires a hostname}"
        PUBLIC_MODE="true"
        shift 2
        ;;
      --tunnel-token)
        TUNNEL_TOKEN="${2:?--tunnel-token requires a value}"
        PUBLIC_MODE="true"
        shift 2
        ;;
      --openai-key)
        OPENAI_KEY="${2:?--openai-key requires a value}"
        shift 2
        ;;
      --force-env)
        FORCE_ENV="true"
        shift
        ;;
      --rebuild)
        REBUILD="true"
        shift
        ;;
      --reseed)
        RESEED="true"
        shift
        ;;
      --skip-packages)
        SKIP_PACKAGES="true"
        shift
        ;;
      --skip-build)
        SKIP_BUILD="true"
        shift
        ;;
      --skip-seed)
        SKIP_SEED="true"
        shift
        ;;
      -h|--help)
        usage
        exit 0
        ;;
      *)
        echo "Unknown option: $1" >&2
        usage
        exit 1
        ;;
    esac
  done
}

rand_hex() {
  local num_bytes="$1"
  openssl rand -hex "${num_bytes}"
}

is_port_free() {
  local port="$1"
  uv run python - "${port}" <<'PY'
import socket
import sys

port = int(sys.argv[1])
with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
    sock.settimeout(0.2)
    sys.exit(1 if sock.connect_ex(("127.0.0.1", port)) == 0 else 0)
PY
}

resolve_api_port() {
  local preferred
  preferred="$(get_env_var "API_PORT" "8000")"
  preferred="${preferred:-8000}"

  if has_systemd; then
    API_PORT="${preferred}"
    return 0
  fi

  stop_pid_file "${PID_DIR}/api.pid"
  sleep 0.5

  if is_port_free "${preferred}"; then
    API_PORT="${preferred}"
    return 0
  fi

  local candidate=8180
  while ! is_port_free "${candidate}"; do
    candidate=$((candidate + 1))
  done
  echo "Port ${preferred} is in use by another process; using port ${candidate}."
  API_PORT="${candidate}"
  set_env_var "API_PORT" "${API_PORT}"
  set_env_var "CORS_ORIGINS" \
    "http://127.0.0.1:${API_PORT},http://localhost:${API_PORT}"
}

has_systemd() {
  [[ "${OS_NAME}" == "Linux" ]] \
    && command -v systemctl >/dev/null 2>&1 \
    && [[ -d /run/systemd/system ]]
}

run_docker() {
  if docker info >/dev/null 2>&1; then
    docker "$@"
  elif [[ "${OS_NAME}" == "Linux" ]]; then
    sudo docker "$@"
  else
    echo "Error: Docker is not running. Start Docker Desktop first." >&2
    exit 1
  fi
}

get_env_var() {
  local key="$1"
  local default_val="${2:-}"
  if [[ -f "${ENV_FILE}" ]] && grep -q "^${key}=" "${ENV_FILE}"; then
    grep "^${key}=" "${ENV_FILE}" | tail -n 1 | cut -d= -f2-
  else
    printf '%s' "${default_val}"
  fi
}

set_env_var() {
  local key="$1"
  local value="$2"
  if grep -q "^${key}=" "${ENV_FILE}"; then
    sed -i.bak "s|^${key}=.*|${key}=${value}|" "${ENV_FILE}"
    rm -f "${ENV_FILE}.bak"
  else
    printf '%s=%s\n' "${key}" "${value}" >>"${ENV_FILE}"
  fi
}

ensure_linux_packages() {
  if ! grep -q "/" < <(swapon --show); then
    echo "Creating 4G swapfile for Spark and frontend build headroom..."
    sudo fallocate -l 4G /swapfile
    sudo chmod 600 /swapfile
    sudo mkswap /swapfile >/dev/null
    sudo swapon /swapfile
    if ! grep -q "/swapfile" /etc/fstab; then
      echo "/swapfile none swap sw 0 0" | sudo tee -a /etc/fstab >/dev/null
    fi
  fi

  echo "Installing system packages (Docker, Node.js 20, uv, cloudflared)..."
  sudo apt-get update -y
  sudo apt-get install -y ca-certificates curl gnupg jq openssl

  if ! command -v docker >/dev/null 2>&1; then
    curl -fsSL https://get.docker.com | sudo sh
    sudo usermod -aG docker "${USER}" || true
  fi

  if ! command -v node >/dev/null 2>&1 \
    || [[ "$(node -v | cut -d. -f1 | tr -d v)" -lt 20 ]]; then
    curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
    sudo apt-get install -y nodejs
  fi

  if ! command -v uv >/dev/null 2>&1; then
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="${HOME}/.local/bin:${PATH}"
  fi

  if ! command -v cloudflared >/dev/null 2>&1; then
    sudo mkdir -p --mode=0755 /usr/share/keyrings
    curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg \
      | sudo tee /usr/share/keyrings/cloudflare-main.gpg >/dev/null
    echo "deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main" \
      | sudo tee /etc/apt/sources.list.d/cloudflared.list >/dev/null
    sudo apt-get update -y
    sudo apt-get install -y cloudflared
  fi
}

check_prereqs() {
  export PATH="${HOME}/.local/bin:${PATH}"
  if [[ "${OS_NAME}" == "Linux" && "${SKIP_PACKAGES}" != "true" ]] \
    && command -v apt-get >/dev/null 2>&1; then
    ensure_linux_packages
  fi

  local missing=()
  for bin in docker node npm uv openssl; do
    if ! command -v "${bin}" >/dev/null 2>&1; then
      missing+=("${bin}")
    fi
  done
  if (( ${#missing[@]} > 0 )); then
    echo "Missing required tools: ${missing[*]}" >&2
    exit 1
  fi

  if [[ "${PUBLIC_MODE}" == "true" ]] \
    && ! command -v cloudflared >/dev/null 2>&1; then
    echo "Missing cloudflared for --public mode." >&2
    if [[ "${OS_NAME}" == "Darwin" ]]; then
      echo "Install it once with: brew install cloudflared" >&2
    fi
    exit 1
  fi
}

ensure_env_and_s3_config() {
  mkdir -p "${CACHE_DIR}" "${LOG_DIR}" "${PID_DIR}"

  local effective_workers="${WORKERS:-1}"
  if [[ ! -f "${ENV_FILE}" || "${FORCE_ENV}" == "true" ]]; then
    local pg_pass neo4j_pass valkey_pass s3_key s3_secret litellm_key
    local jwt_secret demo_pass llm_mode cors_origins allowed_hosts
    pg_pass="$(rand_hex 16)"
    neo4j_pass="$(rand_hex 16)"
    valkey_pass="$(rand_hex 16)"
    s3_key="optz_$(rand_hex 10)"
    s3_secret="$(rand_hex 20)"
    litellm_key="sk-optz-$(rand_hex 16)"
    jwt_secret="$(rand_hex 32)"
    demo_pass="$(rand_hex 12)"

    if [[ "${OPENAI_KEY}" == "sk-mock-disabled" ]]; then
      llm_mode="mock"
    else
      llm_mode="live"
    fi

    if [[ -n "${DOMAIN}" ]]; then
      cors_origins="https://${DOMAIN},http://127.0.0.1:8000"
      allowed_hosts="${DOMAIN},127.0.0.1,localhost"
    else
      cors_origins="http://127.0.0.1:8000,http://localhost:8000"
      allowed_hosts="127.0.0.1,localhost"
    fi

    cat >"${S3_CONFIG_FILE}" <<EOF
{
  "identities": [
    {
      "name": "optz_admin",
      "credentials": [
        {
          "accessKey": "${s3_key}",
          "secretKey": "${s3_secret}"
        }
      ],
      "actions": ["Admin", "Read", "List", "Tagging", "Write"]
    }
  ]
}
EOF
    chmod 600 "${S3_CONFIG_FILE}"

    cat >"${ENV_FILE}" <<EOF
# Generated by scripts/deploy.sh
APP_ENV=prod
SEAWEEDFS_S3_CONFIG=./.cache/s3_config.json

S3_ENDPOINT_URL=http://127.0.0.1:8333
S3_REGION=us-east-1
S3_ACCESS_KEY_ID=${s3_key}
S3_SECRET_ACCESS_KEY=${s3_secret}
S3_LOGS_BUCKET=optz-spark-logs
S3_DATA_BUCKET=optz-spark-data
S3_PARQUET_BUCKET=optz-spark-parquet

POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=5432
POSTGRES_USER=optz
POSTGRES_PASSWORD=${pg_pass}
POSTGRES_DB=optz_spark

NEO4J_URI=bolt://127.0.0.1:7687
NEO4J_HTTP_URL=http://127.0.0.1:7474
NEO4J_USER=neo4j
NEO4J_PASSWORD=${neo4j_pass}

QDRANT_URL=http://127.0.0.1:6333
QDRANT_COLLECTION=spark_35_docs

VALKEY_PASSWORD=${valkey_pass}
REDIS_URL=redis://:${valkey_pass}@127.0.0.1:6379/0
REDIS_CACHE_TTL_SECONDS=86400
CELERY_BROKER_URL=redis://:${valkey_pass}@127.0.0.1:6379/1
CELERY_RESULT_BACKEND=redis://:${valkey_pass}@127.0.0.1:6379/2
CELERY_TASK_ALWAYS_EAGER=false

OTEL_OTLP_ENDPOINT=
TRACING_ENABLED=true

LITELLM_URL=http://127.0.0.1:4000
LITELLM_MASTER_KEY=${litellm_key}
LLM_MODE=${llm_mode}
LLM_FAST_MODEL=gpt-4.1-nano
LLM_REASONING_MODEL=gpt-4.1-mini
OPENAI_API_KEY=${OPENAI_KEY}
MAX_COST_PER_RUN_USD=0.05
MAX_EVAL_COST_USD=0.25
MAX_TOKENS_PER_RUN=15000
MAX_AGENT_STEPS=8

API_HOST=127.0.0.1
API_PORT=8000
CORS_ORIGINS=${cors_origins}
ALLOWED_HOSTS=${allowed_hosts}
MAX_REQUEST_BODY_BYTES=1048576
RATE_LIMIT_ENABLED=true
RATE_LIMIT_LOGIN_PER_MIN=6
RATE_LIMIT_RUNS_PER_MIN=3
RATE_LIMIT_ASK_AI_PER_MIN=10
RATE_LIMIT_GLOBAL_PER_MIN=120
MAX_CONCURRENT_SSE_PER_USER=3
SSE_TICKET_TTL_SECONDS=30

AUTH_MODE=local_jwt
JWT_LOCAL_SECRET=${jwt_secret}
JWT_EXP_MINUTES=480
DEMO_USERNAME=optz-demo
DEMO_PASSWORD=${demo_pass}
DEFAULT_TENANT_ID=tenant-demo

SPARK_MASTER_URL=spark://spark-master:7077
SPARK_MASTER_UI_URL=http://127.0.0.1:28080
SPARK_EXECUTOR_INSTANCES=${effective_workers}

FASTEMBED_CACHE_DIR=.cache/fastembed
FASTEMBED_DENSE_MODEL=BAAI/bge-base-en-v1.5
FASTEMBED_SPARSE_MODEL=Qdrant/bm25
FASTEMBED_RERANKER_MODEL=BAAI/bge-reranker-base
EOF
    chmod 600 "${ENV_FILE}"
    echo "Generated hardened ${ENV_FILE} and ${S3_CONFIG_FILE}."
    WORKERS="${effective_workers}"
    return 0
  fi

  # Reconcile existing .env files with Valkey auth and worker/public settings.
  local existing_valkey_pass
  existing_valkey_pass="$(get_env_var "VALKEY_PASSWORD" "")"
  if [[ -z "${existing_valkey_pass}" ]]; then
    existing_valkey_pass="$(rand_hex 16)"
    set_env_var "VALKEY_PASSWORD" "${existing_valkey_pass}"
    set_env_var "REDIS_URL" "redis://:${existing_valkey_pass}@127.0.0.1:6379/0"
    set_env_var "CELERY_BROKER_URL" \
      "redis://:${existing_valkey_pass}@127.0.0.1:6379/1"
    set_env_var "CELERY_RESULT_BACKEND" \
      "redis://:${existing_valkey_pass}@127.0.0.1:6379/2"
  fi

  if [[ "${PUBLIC_MODE}" == "true" ]]; then
    set_env_var "APP_ENV" "prod"
    local cur_auth cur_jwt cur_pass
    cur_auth="$(get_env_var "AUTH_MODE" "local_dev")"
    if [[ "${cur_auth}" == "local_dev" ]]; then
      set_env_var "AUTH_MODE" "local_jwt"
    fi
    cur_jwt="$(get_env_var "JWT_LOCAL_SECRET" "")"
    if [[ "${#cur_jwt}" -lt 32 \
      || "${cur_jwt}" == "optz-spark-local-dev-jwt-secret-change-in-prod" ]]; then
      set_env_var "JWT_LOCAL_SECRET" "$(rand_hex 32)"
    fi
    cur_pass="$(get_env_var "DEMO_PASSWORD" "")"
    if [[ "${#cur_pass}" -lt 16 || "${cur_pass}" == "optz-demo-pass" ]]; then
      set_env_var "DEMO_USERNAME" "$(get_env_var "DEMO_USERNAME" "optz-demo")"
      set_env_var "DEMO_PASSWORD" "$(rand_hex 12)"
    fi
  fi

  if [[ -n "${WORKERS}" ]]; then
    set_env_var "SPARK_EXECUTOR_INSTANCES" "${WORKERS}"
  else
    WORKERS="$(get_env_var "SPARK_EXECUTOR_INSTANCES" "1")"
    WORKERS="${WORKERS:-1}"
  fi
}

stop_pid_file() {
  local pid_file="$1"
  if [[ -f "${pid_file}" ]]; then
    local pid
    pid="$(cat "${pid_file}")"
    if [[ -n "${pid}" ]] && kill -0 "${pid}" 2>/dev/null; then
      kill -TERM "${pid}" 2>/dev/null || true
    fi
    rm -f "${pid_file}"
  fi
}

start_public_tunnel() {
  if [[ "${PUBLIC_MODE}" != "true" ]]; then
    return 0
  fi

  if [[ -n "${TUNNEL_TOKEN}" ]]; then
    if has_systemd; then
      sudo mkdir -p /etc/optz-spark
      sudo chmod 700 /etc/optz-spark
      printf 'TUNNEL_TOKEN=%s\n' "${TUNNEL_TOKEN}" \
        | sudo tee /etc/optz-spark/tunnel.env >/dev/null
      sudo chmod 600 /etc/optz-spark/tunnel.env

      sudo tee /etc/systemd/system/optz-tunnel.service >/dev/null <<'EOF'
[Unit]
Description=Cloudflare Tunnel for Optz-Spark
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
EnvironmentFile=/etc/optz-spark/tunnel.env
ExecStart=/usr/bin/cloudflared tunnel --no-autoupdate run
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
      sudo systemctl daemon-reload
      sudo systemctl enable optz-tunnel.service
      sudo systemctl restart optz-tunnel.service
    else
      stop_pid_file "${PID_DIR}/tunnel.pid"
      TUNNEL_TOKEN="${TUNNEL_TOKEN}" nohup cloudflared tunnel \
        --no-autoupdate run >"${LOG_DIR}/tunnel.log" 2>&1 &
      echo "$!" >"${PID_DIR}/tunnel.pid"
    fi

    if [[ -n "${DOMAIN}" ]]; then
      PUBLIC_URL="https://${DOMAIN}"
      set_env_var "CORS_ORIGINS" \
        "https://${DOMAIN},http://127.0.0.1:${API_PORT}"
      set_env_var "ALLOWED_HOSTS" "${DOMAIN},127.0.0.1,localhost"
    fi
    return 0
  fi

  # Free zero-domain quick tunnel: start cloudflared and capture its HTTPS host.
  local tunnel_log="${LOG_DIR}/tunnel.log"
  : >"${tunnel_log}"
  echo "Starting Cloudflare quick tunnel..."
  if has_systemd; then
    sudo tee /etc/systemd/system/optz-tunnel.service >/dev/null <<EOF
[Unit]
Description=Cloudflare Quick Tunnel for Optz-Spark
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=${USER}
ExecStart=/usr/bin/cloudflared tunnel --no-autoupdate --url http://127.0.0.1:${API_PORT}
StandardOutput=append:${tunnel_log}
StandardError=append:${tunnel_log}
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
    sudo systemctl daemon-reload
    sudo systemctl enable optz-tunnel.service
    sudo systemctl restart optz-tunnel.service
  else
    stop_pid_file "${PID_DIR}/tunnel.pid"
    nohup cloudflared tunnel --no-autoupdate --url "http://127.0.0.1:${API_PORT}" \
      </dev/null >"${tunnel_log}" 2>&1 &
    echo "$!" >"${PID_DIR}/tunnel.pid"
    disown 2>/dev/null || true
  fi

  local elapsed=0 found_url=""
  while (( elapsed < 25 )); do
    found_url="$(grep -Eo 'https://[a-z0-9-]+\.trycloudflare\.com' \
      "${tunnel_log}" | head -n 1 || true)"
    if [[ -n "${found_url}" ]]; then
      break
    fi
    sleep 1
    elapsed=$((elapsed + 1))
  done

  if [[ -z "${found_url}" ]]; then
    echo "Error: Could not read trycloudflare.com URL from ${tunnel_log}." >&2
    exit 1
  fi

  PUBLIC_URL="${found_url}"
  DOMAIN="${found_url#https://}"
  set_env_var "CORS_ORIGINS" "${PUBLIC_URL},http://127.0.0.1:${API_PORT}"
  set_env_var "ALLOWED_HOSTS" "${DOMAIN},127.0.0.1,localhost"
  echo "Public tunnel ready: ${PUBLIC_URL}"
}

build_app() {
  if [[ "${SKIP_BUILD}" == "true" ]]; then
    return 0
  fi
  cd "${REPO_ROOT}"
  if [[ "${REBUILD}" == "true" || ! -d "${REPO_ROOT}/.venv" ]]; then
    echo "Syncing Python environment..."
    uv sync --python 3.12 --inexact
  fi

  local auth_mode built_mode_file built_mode=""
  auth_mode="$(get_env_var "AUTH_MODE" "local_dev")"
  built_mode_file="${CACHE_DIR}/frontend_auth_mode"
  if [[ -f "${built_mode_file}" ]]; then
    built_mode="$(cat "${built_mode_file}")"
  fi

  if [[ "${REBUILD}" == "true" \
    || ! -f "${REPO_ROOT}/frontend/out/index.html" \
    || "${built_mode}" != "${auth_mode}" ]]; then
    echo "Building static Next.js frontend (AUTH_MODE=${auth_mode})..."
    (
      cd "${REPO_ROOT}/frontend"
      if [[ "${REBUILD}" == "true" || ! -d node_modules ]]; then
        npm ci
      fi
      NEXT_PUBLIC_API_BASE_URL="" \
        NEXT_PUBLIC_AUTH_MODE="${auth_mode}" \
        npm run build
    )
    printf '%s' "${auth_mode}" >"${built_mode_file}"
  else
    echo "Reusing existing static frontend build (pass --rebuild to force)."
  fi
}

start_containers_and_seed() {
  cd "${REPO_ROOT}"
  echo "Starting Docker backing services (${WORKERS} Spark worker(s))..."
  if [[ "${WORKERS}" == "2" ]]; then
    run_docker compose -f "${COMPOSE_FILE}" --profile two-workers up -d --build --remove-orphans
  else
    run_docker compose -f "${COMPOSE_FILE}" stop spark-worker-2 2>/dev/null || true
    run_docker compose -f "${COMPOSE_FILE}" rm -f spark-worker-2 2>/dev/null || true
    run_docker compose -f "${COMPOSE_FILE}" up -d --build --remove-orphans
  fi

  echo "Waiting for backing services to become healthy (timeout 90s)..."
  local start_ts="${SECONDS}" health_out="" healthy="false"
  while (( SECONDS - start_ts < 90 )); do
    if health_out="$(uv run python -m optz_spark.cli health 2>&1)"; then
      healthy="true"
      break
    fi
    local waiting_on
    waiting_on="$(printf '%s' "${health_out}" \
      | uv run python -c '
import json, sys
try:
    items = json.loads(sys.stdin.read())
    bad = [x["service"] for x in items if not x.get("healthy")]
    print(", ".join(bad) if bad else "initializing")
except Exception:
    print("initializing")
' 2>/dev/null || echo "initializing")"
    echo "  Waiting ($((SECONDS - start_ts))s): ${waiting_on}"
    sleep 3
  done

  if [[ "${healthy}" != "true" ]]; then
    echo "Error: Backing services failed health check after 90s:" >&2
    echo "${health_out}" >&2
    exit 1
  fi
  echo "All backing services are healthy."

  if [[ "${SKIP_SEED}" != "true" ]]; then
    echo "Applying PostgreSQL migrations..."
    uv run alembic -c backend/alembic.ini upgrade head

    local qdrant_ready="false" qdrant_json=""
    qdrant_json="$(curl -fsS --max-time 3 \
      "http://127.0.0.1:6333/collections/spark_35_docs" 2>/dev/null || true)"
    if grep -Eq '"points_count":[1-9]' <<<"${qdrant_json}"; then
      qdrant_ready="true"
    fi

    if [[ "${RESEED}" == "true" || "${qdrant_ready}" != "true" ]]; then
      echo "Seeding Neo4j ontology and Qdrant Spark 3.5 docs..."
      uv run python -m optz_spark.cli ontology-load
      uv run python -m optz_spark.cli rag-ingest
    else
      echo "Neo4j/Qdrant already seeded (pass --reseed to force)."
    fi
  fi
}

wait_for_api() {
  local start_ts="${SECONDS}" api_pid=""
  if [[ -f "${PID_DIR}/api.pid" ]]; then
    api_pid="$(cat "${PID_DIR}/api.pid")"
  fi
  while (( SECONDS - start_ts < 45 )); do
    if curl -fsS --max-time 2 "http://127.0.0.1:${API_PORT}/health/live" \
      >/dev/null 2>&1; then
      return 0
    fi
    if [[ -n "${api_pid}" ]] && ! kill -0 "${api_pid}" 2>/dev/null; then
      echo "Error: FastAPI exited early. Log tail:" >&2
      tail -n 25 "${LOG_DIR}/api.log" >&2 || true
      exit 1
    fi
    sleep 1
  done
  echo "Error: API did not answer /health/live within 45s. Log tail:" >&2
  tail -n 25 "${LOG_DIR}/api.log" >&2 || true
  exit 1
}

start_app_services() {
  if has_systemd; then
    local uv_bin
    uv_bin="$(command -v uv)"

    sudo tee /etc/systemd/system/optz-api.service >/dev/null <<EOF
[Unit]
Description=Optz-Spark FastAPI + Static UI Server
After=network-online.target docker.service
Requires=docker.service

[Service]
Type=simple
User=${USER}
WorkingDirectory=${REPO_ROOT}
Environment=PATH=${HOME}/.local/bin:/usr/local/bin:/usr/bin:/bin
ExecStart=${uv_bin} run uvicorn optz_spark.api.app:get_asgi_app --factory --host 127.0.0.1 --port ${API_PORT}
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

    sudo tee /etc/systemd/system/optz-worker.service >/dev/null <<EOF
[Unit]
Description=Optz-Spark Celery Worker (1 Concurrent Spark Job)
After=network-online.target docker.service
Requires=docker.service

[Service]
Type=simple
User=${USER}
WorkingDirectory=${REPO_ROOT}
Environment=PATH=${HOME}/.local/bin:/usr/local/bin:/usr/bin:/bin
ExecStart=${uv_bin} run celery -A optz_spark.worker.celery_app:celery_app worker --loglevel=info --pool=solo --concurrency=1
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

    sudo systemctl daemon-reload
    sudo systemctl enable optz-api.service optz-worker.service
    sudo systemctl restart optz-api.service optz-worker.service
  else
    cd "${REPO_ROOT}"
    stop_pid_file "${PID_DIR}/api.pid"
    stop_pid_file "${PID_DIR}/worker.pid"

    nohup uv run uvicorn optz_spark.api.app:get_asgi_app --factory \
      --host 127.0.0.1 --port "${API_PORT}" \
      </dev/null >"${LOG_DIR}/api.log" 2>&1 &
    echo "$!" >"${PID_DIR}/api.pid"
    disown 2>/dev/null || true

    nohup uv run celery -A optz_spark.worker.celery_app:celery_app worker \
      --loglevel=info --pool=solo --concurrency=1 \
      </dev/null >"${LOG_DIR}/worker.log" 2>&1 &
    echo "$!" >"${PID_DIR}/worker.pid"
    disown 2>/dev/null || true
  fi
  wait_for_api
}

seed_default_demo_run() {
  local demo_user demo_pass
  demo_user="$(get_env_var "DEMO_USERNAME" "demo")"
  demo_pass="$(get_env_var "DEMO_PASSWORD" "optz-demo-pass")"
  API_PORT="${API_PORT}" \
    DEMO_USERNAME="${demo_user}" \
    DEMO_PASSWORD="${demo_pass}" \
    uv run python "${REPO_ROOT}/scripts/seed_default_run.py" || \
    echo "Warning: default startup run seed failed; you can trigger runs in the UI." >&2
}

print_summary() {
  local demo_user demo_pass
  demo_user="$(get_env_var "DEMO_USERNAME" "demo")"
  demo_pass="$(get_env_var "DEMO_PASSWORD" "optz-demo-pass")"

  cat <<EOF

Optz-Spark is live.
  Local URL:       http://127.0.0.1:${API_PORT}/login/
EOF
  if [[ -n "${PUBLIC_URL}" ]]; then
    echo "  Public HTTPS:    ${PUBLIC_URL}/login/"
  fi
  cat <<EOF
  Spark Workers:   ${WORKERS}
  Login Username:  ${demo_user}
  Login Password:  ${demo_pass}
  Stop Command:    make stop
EOF
}

main() {
  parse_args "$@"
  check_prereqs
  ensure_env_and_s3_config
  resolve_api_port
  start_public_tunnel
  build_app
  start_containers_and_seed
  start_app_services
  seed_default_demo_run
  print_summary
}

main "$@"
