# LLM SaaS Observability Prototype

[![ci](https://github.com/brow1998/grafana-poc/actions/workflows/ci.yml/badge.svg)](https://github.com/brow1998/grafana-poc/actions/workflows/ci.yml)

Enterprise **LLM as a Service** observability POC: realistic telemetry pipeline (Redpanda → ClickHouse + Prometheus + Loki) and five **English** Grafana dashboards tuned for different audiences (executives, FinOps, engineering, SRE, platform).

## Architecture

```
Simulator (Python) → Redpanda (Kafka API)
                        ├→ ClickHouse Writer → ClickHouse (analytics)
                        ├→ Prom Exporter → Prometheus (real-time metrics)
                        └→ Loki Shipper → Loki (error logs)
                                              ↓
                                         Grafana (5 dashboards)
```

## Prerequisites

- Docker & Docker Compose
- [uv](https://docs.astral.sh/uv/) for the helper scripts and tests
- ~8 GB free RAM (ClickHouse + Redpanda + Grafana)
- Ports: `3000` (Grafana), `9090` (Prometheus), `8123` (ClickHouse), `8081` (simulator), `8000` (metrics)

## Quick Start

```bash
docker compose up -d --build
docker compose ps

# Optional: backfill 30 minutes of history before a demo
uv run python scripts/seed.py localhost 30 800

# Grafana: http://localhost:3000  (admin / admin)
# Set time range to "Last 30 minutes" (top right).

# If panels show errors, reset Grafana state (reloads datasource + dashboards):
./scripts/reset_grafana_state.sh

# Validate all dashboard queries:
uv run python scripts/validate_dashboards.py

# Regenerate dashboards after editing scripts/generate_dashboards.py:
uv run python scripts/generate_dashboards.py
docker compose restart grafana
```

## Dashboards (by audience)

Each dashboard starts with an **audience banner** (who it is for, what to skip). Cross-links appear in the dashboard menu.

| Dashboard | UID | Primary audience | Focus |
|-----------|-----|------------------|--------|
| Executive Overview | `llm-exec` | Executives, product, finance | Cost MTD, $/Mtok, DAU, truncation & safety rates, adoption |
| Cost & FinOps | `llm-cost` | FinOps, procurement | Spend by model/tier, $/Mtok tables, tenant chargeback |
| Performance & SLO | `llm-perf` | Engineering, LLM platform | Latency, TTFT, streaming UX, context pressure, health stats |
| Reliability | `llm-reliability` | SRE, on-call | Errors, 429s, retries, fallbacks, Loki logs |
| Capacity & Ops | `llm-capacity` | Platform / infra | Throughput & saturation **by model**; demo `TARGET_EPS` at bottom |

**Note:** Colored SLO stats on *Performance & SLO* are **visual thresholds** for demos, not provisioned Grafana Alerting rules.

## Simulator

- **Default target**: 2,500 events/s (`TARGET_EPS`)
- **Workers**: 4 asyncio processes
- **Models**: gpt-3.5-turbo, gpt-4-turbo, claude-3.7-sonnet, llama-3.1-70b, embeddings
- **Tenants**: 50 (Zipf distribution; enterprise / pro / free tiers)

### Inject incidents (live demo)

```bash
chmod +x scripts/*.sh

./scripts/inject-incident.sh latency-spike claude-3.7-sonnet
./scripts/inject-incident.sh rate-limit-storm tnt_001
./scripts/inject-incident.sh truncation-surge gpt-4-turbo
./scripts/inject-incident.sh provider-outage openai
./scripts/inject-incident.sh content-filter-spike
./scripts/inject-incident.sh context-bomb
```

### Benchmark

```bash
./scripts/bench.sh
```

## Demo script (7–10 min)

1. **Executive Overview** — cost MTD, $/Mtok, DAU, truncation; model/tenant mix
2. **Cost & FinOps** — $/Mtok table, enterprise tenant drill-down
3. `./scripts/inject-incident.sh latency-spike claude-3.7-sonnet` → **Performance & SLO** (p95 latency, TTFT)
4. `./scripts/inject-incident.sh truncation-surge gpt-4-turbo` → **Executive** (truncation rate rises)
5. `./scripts/inject-incident.sh provider-outage openai` → **Reliability** (fallbacks, retries, Loki)
6. **Capacity & Ops** — tokens/s and USD/s by model; scroll to **demo** TARGET_EPS section
7. Back to **Executive** — cost vs product health narrative

## Prometheus metrics

| Metric | Description |
|--------|-------------|
| `llm_requests_total` | Requests by tenant/model/status |
| `llm_tokens_total` | Input/output/cached tokens |
| `llm_cost_usd_total` | Accumulated cost (USD) |
| `llm_latency_ms` / `llm_ttft_ms` | Latency histograms |
| `llm_tokens_per_second` | Generation throughput |
| `llm_inter_token_latency_ms` | Streaming smoothness |
| `llm_context_utilization_ratio` | Context window fill ratio |
| `llm_finish_reason_total` | stop / length / content_filter / tool_calls |
| `llm_fallback_activations_total` | Fallback routing events |
| `llm_concurrent_requests` | In-flight requests per model |

## Screenshots

<details>
<summary><strong>View all dashboard screenshots</strong></summary>

<details>
<summary>overview</summary>

![overview](screenshots/overview.png)

</details>

<details>
<summary>executive-overview</summary>

![executive-overview](screenshots/executive-overview.png)

![executive-overview-2](screenshots/executive-overview-2.png)

</details>

<details>
<summary>performance-slo</summary>

![performance-slo](screenshots/performance-slo.png)

![performance-slo-2](screenshots/performance-slo-2.png)

![performance-slo-3](screenshots/performance-slo-3.png)

</details>

<details>
<summary>reliability</summary>

![reliability](screenshots/reliability.png)

![reliability-2](screenshots/reliability-2.png)

</details>

<details>
<summary>capacity-and-ops</summary>

![capacity-and-ops](screenshots/capacity-and-ops.png)

</details>

</details>

## Data guarantees

- **No lost events.** The ClickHouse writer commits Kafka offsets only after ClickHouse accepts a
  batch, so a crash replays the batch instead of dropping it (at-least-once).
- **Seeding is safe to repeat.** `scripts/seed.py` backfills only when there is no history yet;
  a second run is a no-op instead of doubling every dashboard.
- **Dashboards can't drift.** They are generated by `scripts/generate_dashboards.py`; a test fails
  if the committed JSON no longer matches the generator.
- **Costs add up.** Cached input tokens are billed at the model's discounted input price; tests pin
  that a request can never cost less than zero or more than its uncached price.

## Tests

```bash
uv run pytest          # simulator, writer and dashboard tests; no services needed
```

CI also boots the whole stack, seeds it and runs `scripts/validate_dashboards.py` against
ClickHouse, Prometheus and Loki, so every panel query is checked on each push.

## Project layout

```
├── docker-compose.yml
├── simulator/
├── consumers/           # clickhouse_writer, prom_exporter, loki_shipper
├── clickhouse/init/
├── grafana/
├── prometheus/
├── loki/
└── scripts/             # generate_dashboards.py, validate, seed, inject-incident
```

## Load tuning

In `docker-compose.yml` under `simulator`:

```yaml
environment:
  TARGET_EPS: "2500"   # use 500 on smaller machines
  WORKERS: "4"
```

## Stop and reset

```bash
docker compose down
docker compose down -v   # removes volumes (full reset)
```

## Troubleshooting

- **No Grafana data**: wait 1–2 min for the pipeline to fill; run `scripts/seed.py`
- **Empty ClickHouse**: `docker compose logs consumer-clickhouse`
- **ClickHouse plugin**: installed on first Grafana boot (~1 min)
- **Empty Loki**: expected at low error rates; run `provider-outage` or `rate-limit-storm`

## License

[MIT](LICENSE)
