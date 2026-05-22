#!/usr/bin/env bash
# Ramp simulator load via TARGET_EPS env (requires compose restart) or check actual throughput

set -euo pipefail

PROM="${PROMETHEUS_URL:-http://localhost:9090}"

echo "=== LLM Observability Benchmark ==="
echo "Prometheus: ${PROM}"
echo ""

for i in 1 2 3 4 5; do
  RPS=$(curl -sS "${PROM}/api/v1/query" --data-urlencode 'query=sum(rate(llm_requests_total[1m]))' | python3 -c "import sys,json; d=json.load(sys.stdin); v=d['data']['result']; print(v[0]['value'][1] if v else '0')" 2>/dev/null || echo "n/a")
  EPS=$(curl -sS "${PROM}/api/v1/query" --data-urlencode 'query=simulator_actual_eps' | python3 -c "import sys,json; d=json.load(sys.stdin); v=d['data']['result']; print(v[0]['value'][1] if v else '0')" 2>/dev/null || echo "n/a")
  TOKENS=$(curl -sS "${PROM}/api/v1/query" --data-urlencode 'query=sum(rate(llm_tokens_total[1m]))' | python3 -c "import sys,json; d=json.load(sys.stdin); v=d['data']['result']; print(v[0]['value'][1] if v else '0')" 2>/dev/null || echo "n/a")
  echo "[$(date +%H:%M:%S)] RPS=${RPS}  EPS=${EPS}  tokens/s=${TOKENS}"
  sleep 10
done

echo ""
echo "Done. Target EPS is configured in docker-compose (simulator TARGET_EPS)."
