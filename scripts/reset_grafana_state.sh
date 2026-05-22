#!/usr/bin/env bash
# Reset Grafana DB so provisioned datasources/dashboards reload cleanly (fixes stale panel errors).
set -euo pipefail
cd "$(dirname "$0")/.."
PROJECT="${COMPOSE_PROJECT_NAME:-grafana-poc}"
echo "Stopping Grafana and removing its volume (project: ${PROJECT})..."
docker compose stop grafana
docker rm -f "${PROJECT}-grafana-1" 2>/dev/null || true
docker volume rm "${PROJECT}_grafana_data" 2>/dev/null || true
/usr/bin/python3 scripts/generate_dashboards.py 2>/dev/null || python3 scripts/generate_dashboards.py
docker compose up -d grafana
echo "Wait ~30s for plugin install, then open http://localhost:3000 (admin/admin)"
echo "Set time range: Last 30 minutes"
