#!/usr/bin/env bash
# Usage: ./scripts/inject-incident.sh <scenario> [target] [duration_sec]
# Scenarios: latency-spike, rate-limit-storm, truncation-surge, content-filter-spike, provider-outage, context-bomb

set -euo pipefail

SCENARIO="${1:?Usage: inject-incident.sh <scenario> [target] [duration_sec]}"
TARGET="${2:-}"
DURATION="${3:-120}"
HOST="${SIMULATOR_HOST:-http://localhost:8081}"

PAYLOAD=$(cat <<EOF
{"scenario": "${SCENARIO}", "target": "${TARGET}", "duration_sec": ${DURATION}}
EOF
)

echo "Triggering ${SCENARIO} target=${TARGET} duration=${DURATION}s on ${HOST}"
curl -sS -X POST "${HOST}/scenarios/incident" \
  -H "Content-Type: application/json" \
  -d "${PAYLOAD}" | jq . 2>/dev/null || cat

echo ""
echo "Active scenarios:"
curl -sS "${HOST}/scenarios" | jq . 2>/dev/null || curl -sS "${HOST}/scenarios"
