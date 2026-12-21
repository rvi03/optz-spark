#!/usr/bin/env bash
set -euo pipefail

# Submit a curated Spark 3.5 workload inside the local Spark Master container.
usage() {
  echo "Usage: $0 <job_id> [baseline|patched]" >&2
  exit 1
}

main() {
  if [[ $# -lt 1 || $# -gt 2 ]]; then
    usage
  fi
  local job_id="$1"
  local variant="${2:-baseline}"
  local repo_root
  repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
  "${repo_root}/.venv/bin/python" -m optz_spark.cli spark-run "${job_id}" \
    --variant "${variant}"
}

main "$@"
