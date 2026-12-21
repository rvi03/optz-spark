#!/usr/bin/env bash
set -euo pipefail

# Stop Optz-Spark app services and Docker containers on both macOS and Linux.

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
readonly REPO_ROOT
readonly COMPOSE_FILE="${REPO_ROOT}/docker-compose.yml"
readonly PID_DIR="${REPO_ROOT}/.cache/pids"

run_docker() {
  if docker info >/dev/null 2>&1; then
    docker "$@"
  else
    sudo docker "$@"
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

main() {
  if [[ "$(uname -s)" == "Linux" ]] && command -v systemctl >/dev/null 2>&1 \
    && [[ -d /run/systemd/system ]]; then
    sudo systemctl stop optz-worker.service optz-api.service 2>/dev/null || true
    if systemctl is-active --quiet optz-tunnel.service 2>/dev/null; then
      sudo systemctl stop optz-tunnel.service
    fi
  else
    stop_pid_file "${PID_DIR}/api.pid"
    stop_pid_file "${PID_DIR}/worker.pid"
    stop_pid_file "${PID_DIR}/tunnel.pid"
  fi

  cd "${REPO_ROOT}"
  run_docker compose -f "${COMPOSE_FILE}" --profile two-workers down
  echo "Optz-Spark stopped (Docker volumes preserved)."
}

main "$@"
