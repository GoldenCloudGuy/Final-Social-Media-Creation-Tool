#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" >/dev/null 2>&1 && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_DIR"

if [[ "${1:-}" == "--port" ]]; then
  docker compose port app 8000 | awk -F: 'END{print $NF}'
  exit 0
fi

docker compose up -d --build

PORT="$(docker compose port app 8000 | awk -F: 'END{print $NF}')"
echo "Service is running on http://localhost:${PORT}"


