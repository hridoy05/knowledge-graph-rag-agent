#!/usr/bin/env bash
# Verify local infrastructure is healthy and, optionally, that Redis data
# survives a restart. Usage: infra/smoke.sh [--persistence]
set -euo pipefail

cd "$(dirname "$0")/.."

containers=(kgrag-postgres kgrag-neo4j kgrag-redis)
persistence=false
if [[ "${1:-}" == "--persistence" ]]; then
  persistence=true
fi

wait_for_healthy() {
  local attempts=30
  for ((i = 1; i <= attempts; i++)); do
    local all_healthy=true
    for container in "${containers[@]}"; do
      local status
      status=$(docker inspect -f \
        '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' \
        "$container" 2>/dev/null || echo missing)
      if [[ "$status" != "healthy" ]]; then
        all_healthy=false
      fi
    done
    if $all_healthy; then
      return 0
    fi
    sleep 2
  done
  echo "Services did not become healthy in time." >&2
  docker compose ps >&2
  return 1
}

echo "Waiting for PostgreSQL, Neo4j, and Redis to become healthy..."
wait_for_healthy
echo "All services are healthy."

if $persistence; then
  echo "Checking Redis data survives a restart..."
  docker exec kgrag-redis redis-cli set kgrag:smoke ok >/dev/null
  docker compose restart redis >/dev/null
  wait_for_healthy
  value=$(docker exec kgrag-redis redis-cli get kgrag:smoke)
  if [[ "$value" != "ok" ]]; then
    echo "Persistence check failed: expected 'ok', got '$value'." >&2
    exit 1
  fi
  docker exec kgrag-redis redis-cli del kgrag:smoke >/dev/null
  echo "Persistence check passed."
fi
