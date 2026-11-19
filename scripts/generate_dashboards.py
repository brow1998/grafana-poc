#!/usr/bin/env python3
"""Generate Grafana dashboards — English copy, audience-aware layout."""

from __future__ import annotations

import json
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "grafana" / "dashboards"
TF = "$__timeFilter(ts)"


# --- builders ---


def ch(sql: str, qtype: str = "table", ref: str = "A") -> dict:
    return {
        "datasource": {"type": "grafana-clickhouse-datasource", "uid": "clickhouse"},
        "editorType": "sql",
        "format": 1,
        "queryType": qtype,
        "pluginVersion": "4.10.1",
        "refId": ref,
        "meta": {
            "builderOptions": {
                "columns": [],
                "database": "llm_observability",
                "limit": 1000,
                "mode": "list",
                "queryType": qtype,
                "table": "llm_events",
            }
        },
        "rawSql": sql,
    }


def prom(expr: str, legend: str = "", ref: str = "A") -> dict:
    return {
        "datasource": {"type": "prometheus", "uid": "prometheus"},
        "expr": expr,
        "refId": ref,
        "editorMode": "code",
        "range": True,
        "legendFormat": legend,
    }


def prom_multi(items: list[tuple[str, str]]) -> list[dict]:
    return [prom(e, l, chr(65 + i)) for i, (e, l) in enumerate(items)]


def loki(expr: str) -> dict:
    return {"datasource": {"type": "loki", "uid": "loki"}, "expr": expr, "refId": "A"}


def dash(uid: str, title: str, panels: list, *, tags: list[str], desc: str = "", refresh: str = "10s") -> dict:
    return {
        "uid": uid,
        "title": title,
        "description": desc,
        "tags": tags + ["llm"],
        "timezone": "browser",
        "schemaVersion": 39,
        "version": 22,
        "refresh": refresh,
        "time": {"from": "now-30m", "to": "now"},
        "panels": panels,
        "links": [
            {"title": "Executive", "url": "/d/llm-exec"},
            {"title": "Cost & FinOps", "url": "/d/llm-cost"},
            {"title": "Performance", "url": "/d/llm-perf"},
            {"title": "Reliability", "url": "/d/llm-reliability"},
            {"title": "Capacity", "url": "/d/llm-capacity"},
        ],
    }


def text_panel(id_, content: str, x, y, w, h) -> dict:
    return {
        "id": id_,
        "type": "text",
        "title": "",
        "gridPos": {"h": h, "w": w, "x": x, "y": y},
        "options": {"mode": "markdown", "content": content},
        "transparent": True,
    }


def _fc(unit=None, thresholds=None, draw="line"):
    d = {"custom": {"drawStyle": draw, "fillOpacity": 12, "lineWidth": 2}}
    if unit:
        d["unit"] = unit
    if thresholds:
        d["thresholds"] = thresholds
    return {"defaults": d}


def stat_ch(id_, title, sql, x, y, w=4, h=4, desc="", unit=None, thr=None):
    p = {
        "id": id_,
        "type": "stat",
        "title": title,
        "gridPos": {"h": h, "w": w, "x": x, "y": y},
        "datasource": {"type": "grafana-clickhouse-datasource", "uid": "clickhouse"},
        "targets": [ch(sql)],
        "fieldConfig": _fc(unit, thr),
    }
    if desc:
        p["description"] = desc
    return p


def stat_prom(id_, title, expr, x, y, w=4, h=4, desc="", unit=None, thr=None, legend=""):
    p = {
        "id": id_,
        "type": "stat",
        "title": title,
        "gridPos": {"h": h, "w": w, "x": x, "y": y},
        "datasource": {"type": "prometheus", "uid": "prometheus"},
        "targets": [prom(expr, legend)],
        "fieldConfig": _fc(unit, thr),
    }
    if desc:
        p["description"] = desc
    return p


def ts_prom(id_, title, items, x, y, w, h, desc="", unit=None):
    p = {
        "id": id_,
        "type": "timeseries",
        "title": title,
        "gridPos": {"h": h, "w": w, "x": x, "y": y},
        "datasource": {"type": "prometheus", "uid": "prometheus"},
        "targets": prom_multi(items),
        "options": {"legend": {"displayMode": "table", "placement": "bottom", "calcs": ["mean", "lastNotNull"]}},
        "fieldConfig": _fc(unit),
    }
    if desc:
        p["description"] = desc
    return p


def ts_ch_tier(id_, title, sql, x, y, w, h, desc=""):
    p = {
        "id": id_,
        "type": "timeseries",
        "title": title,
        "gridPos": {"h": h, "w": w, "x": x, "y": y},
        "datasource": {"type": "grafana-clickhouse-datasource", "uid": "clickhouse"},
        "targets": [ch(sql)],
        "transformations": [{"id": "partitionByValues", "options": {"fields": ["tenant_tier"]}}],
        "fieldConfig": _fc("currencyUSD"),
        "options": {"legend": {"displayMode": "table", "placement": "bottom"}},
    }
    if desc:
        p["description"] = desc
    return p


def table_ch(id_, title, sql, x, y, w, h, desc=""):
    p = {
        "id": id_,
        "type": "table",
        "title": title,
        "gridPos": {"h": h, "w": w, "x": x, "y": y},
        "datasource": {"type": "grafana-clickhouse-datasource", "uid": "clickhouse"},
        "targets": [ch(sql)],
    }
    if desc:
        p["description"] = desc
    return p


def bar_ch(id_, title, sql, x, y, w, h, desc=""):
    p = {
        "id": id_,
        "type": "barchart",
        "title": title,
        "gridPos": {"h": h, "w": w, "x": x, "y": y},
        "datasource": {"type": "grafana-clickhouse-datasource", "uid": "clickhouse"},
        "targets": [ch(sql)],
        "options": {"orientation": "horizontal", "legend": {"displayMode": "list"}},
    }
    if desc:
        p["description"] = desc
    return p


def pie_ch(id_, title, sql, x, y, w, h, desc=""):
    p = {
        "id": id_,
        "type": "piechart",
        "title": title,
        "gridPos": {"h": h, "w": w, "x": x, "y": y},
        "datasource": {"type": "grafana-clickhouse-datasource", "uid": "clickhouse"},
        "targets": [ch(sql)],
        "options": {
            "reduceOptions": {"fields": "/^cost$/", "values": True},
            "legend": {"displayMode": "table", "placement": "right"},
        },
    }
    if desc:
        p["description"] = desc
    return p


# Threshold presets (visual cues — not Grafana Alerting rules)
THR_PCT_GOOD = {
    "mode": "absolute",
    "steps": [{"color": "green", "value": None}, {"color": "yellow", "value": 95}, {"color": "red", "value": 90}],
}
THR_PCT_LOW_GOOD = {
    "mode": "absolute",
    "steps": [{"color": "green", "value": None}, {"color": "yellow", "value": 2}, {"color": "red", "value": 5}],
}
THR_MS_LAT = {
    "mode": "absolute",
    "steps": [{"color": "green", "value": None}, {"color": "yellow", "value": 3000}, {"color": "red", "value": 10000}],
}
THR_MS_TTFT = {
    "mode": "absolute",
    "steps": [{"color": "green", "value": None}, {"color": "yellow", "value": 1500}, {"color": "red", "value": 2000}],
}


AUD_EXEC = (
    "**Audience:** Executives, product leaders, finance partners  \n"
    "**Use this view for:** spend, adoption, and product-quality signals (truncation, safety filters).  \n"
    "**Skip:** per-tenant debugging and simulator tuning — see *Reliability* and *Capacity* dashboards."
)
AUD_COST = (
    "**Audience:** FinOps, procurement, platform economics  \n"
    "**Use this view for:** unit economics ($/Mtok), spend by model/tier, tenant chargeback tables.  \n"
    "**Skip:** latency SLOs — see *Performance & SLO*."
)
AUD_PERF = (
    "**Audience:** Engineering, LLM platform, SRE  \n"
    "**Use this view for:** latency, TTFT, streaming quality, context pressure, error-budget style KPIs.  \n"
    "**Skip:** executive budget roll-ups — see *Executive Overview* and *Cost & FinOps*."
)
AUD_REL = (
    "**Audience:** SRE, on-call, incident response  \n"
    "**Use this view for:** errors, rate limits, retries, fallbacks, provider outages, raw error logs.  \n"
    "**Skip:** cost allocation — see *Cost & FinOps*."
)
AUD_CAP = (
    "**Audience:** Platform / infra engineers running this POC  \n"
    "**Use this view for:** real throughput and saturation **by model** (tokens/s, $/s, RPS).  \n"
    "**Demo-only section (bottom):** `TARGET_EPS` compares planned vs actual simulator load — not a production KPI."
)


# =============================================================================
# 1. EXECUTIVE OVERVIEW
# =============================================================================
executive = dash(
    "llm-exec",
    "Executive Overview",
    tags=["executive", "business"],
    desc="High-level business and product health KPIs for LLM API usage.",
    panels=[
        text_panel(1, AUD_EXEC, 0, 0, 24, 2),
        text_panel(2, "#### Key metrics (top row)", 0, 2, 24, 1),
        stat_ch(
            10,
            "Cost MTD (USD)",
            f"SELECT round(sum(cost_usd), 2) FROM llm_observability.llm_events WHERE {TF} AND ts >= toStartOfMonth(now())",
            0,
            3,
            4,
            4,
            "Month-to-date LLM spend.",
            "currencyUSD",
        ),
        stat_ch(
            11,
            "$/Mtok (blended input)",
            f"SELECT round(sum(cost_usd)/nullIf(sum(input_tokens),0)*1e6,4) FROM llm_observability.llm_events WHERE {TF} AND input_tokens>0",
            4,
            3,
            4,
            4,
            "Blended input token unit cost.",
            "currencyUSD",
        ),
        stat_ch(
            12,
            "$/Mtok (blended output)",
            f"SELECT round(sum(cost_usd)/nullIf(sum(output_tokens),0)*1e6,4) FROM llm_observability.llm_events WHERE {TF} AND output_tokens>0",
            8,
            3,
            4,
            4,
            unit="currencyUSD",
        ),
        stat_ch(
            13,
            "DAU",
            f"SELECT uniqExact(user_id) FROM llm_observability.llm_events WHERE {TF}",
            12,
            3,
            4,
            4,
            "Distinct users in the selected time range.",
        ),
        stat_ch(
            14,
            "Truncation rate",
            f"SELECT round(100*countIf(finish_reason='length')/nullIf(count(),0),2) FROM llm_observability.llm_events WHERE {TF} AND status_code=200",
            16,
            3,
            4,
            4,
            "% responses cut off by max tokens — direct UX risk.",
            "percent",
            THR_PCT_LOW_GOOD,
        ),
        stat_ch(
            15,
            "Content-filter rate",
            f"SELECT round(100*countIf(finish_reason='content_filter')/nullIf(count(),0),2) FROM llm_observability.llm_events WHERE {TF} AND status_code=200",
            20,
            3,
            4,
            4,
            "Safety/policy blocks on successful completions.",
            "percent",
            THR_PCT_LOW_GOOD,
        ),
        text_panel(3, "#### Volume & adoption", 0, 7, 24, 1),
        ts_prom(
            20,
            "Request rate (RPS)",
            [("sum(rate(llm_requests_total[1m]))", "total")],
            0,
            8,
            12,
            6,
            "Aggregate API requests per second.",
        ),
        ts_prom(
            21,
            "Token throughput",
            [
                ('sum(rate(llm_tokens_total{direction="input"}[1m]))', "input tokens/s"),
                ('sum(rate(llm_tokens_total{direction="output"}[1m]))', "output tokens/s"),
            ],
            12,
            8,
            12,
            6,
            "Prompt vs completion volume.",
        ),
        text_panel(4, "#### Breakdowns", 0, 14, 24, 1),
        pie_ch(
            30,
            "Cost share by model",
            f"SELECT model, sum(cost_usd) AS cost FROM llm_observability.llm_events WHERE {TF} GROUP BY model ORDER BY cost DESC LIMIT 5",
            0,
            15,
            8,
            7,
            "Which models drive spend.",
        ),
        bar_ch(
            31,
            "Top tenants by volume",
            f"SELECT tenant_id, count() AS requests FROM llm_observability.llm_events WHERE {TF} GROUP BY tenant_id ORDER BY requests DESC LIMIT 5",
            8,
            15,
            8,
            7,
        ),
        ts_prom(
            32,
            "Requests/s by model",
            [("sum by (model) (rate(llm_requests_total[1m]))", "{{model}}")],
            16,
            15,
            8,
            7,
            "Adoption and load per model — one line per model in the legend.",
        ),
        bar_ch(
            33,
            "Requests by region",
            f"SELECT region, count() AS requests FROM llm_observability.llm_events WHERE {TF} GROUP BY region ORDER BY requests DESC",
            0,
            22,
            24,
            5,
        ),
    ],
)

# =============================================================================
# 2. COST & FINOPS
# =============================================================================
cost = dash(
    "llm-cost",
    "Cost & FinOps",
    tags=["finops", "business"],
    desc="Unit economics, tenant chargeback, and spend drivers.",
    refresh="30s",
    panels=[
        text_panel(1, AUD_COST, 0, 0, 24, 2),
        text_panel(2, "#### Spend rate (by dimension)", 0, 2, 24, 1),
        ts_prom(
            10,
            "Cost rate by model (USD/s)",
            [("sum by (model) (rate(llm_cost_usd_total[1m]))", "{{model}}")],
            0,
            3,
            12,
            8,
            "currencyUSD",
            "Spend velocity per model. Compare expensive (GPT-4) vs efficient (Llama) lines.",
        ),
        ts_ch_tier(
            11,
            "Cost by tenant tier (USD per interval)",
            f"SELECT $__timeInterval(ts) AS time, tenant_tier, sum(cost_usd) AS cost FROM llm_observability.llm_events WHERE {TF} GROUP BY time, tenant_tier ORDER BY time",
            12,
            3,
            12,
            8,
            "Stacked view: enterprise vs pro vs free consumption.",
        ),
        text_panel(3, "#### Unit economics & chargeback", 0, 11, 24, 1),
        table_ch(
            20,
            "$/Mtok by model",
            f"SELECT model, provider, round(sum(cost_usd)/nullIf(sum(input_tokens),0)*1e6,4) AS usd_per_mtok_in, round(sum(cost_usd)/nullIf(sum(output_tokens),0)*1e6,4) AS usd_per_mtok_out, sum(input_tokens) AS inp, sum(output_tokens) AS outp FROM llm_observability.llm_events WHERE {TF} GROUP BY model, provider ORDER BY usd_per_mtok_in DESC",
            0,
            12,
            12,
            8,
            "Side-by-side input vs output unit cost — use for model mix decisions.",
        ),
        table_ch(
            21,
            "Tenant drill-down",
            f"SELECT tenant_id, tenant_tier, count() AS requests, sum(cost_usd) / count() AS usd_per_request, sum(cost_usd) AS total_cost_usd FROM llm_observability.llm_events WHERE {TF} GROUP BY tenant_id, tenant_tier ORDER BY total_cost_usd DESC LIMIT 20",
            12,
            12,
            12,
            8,
            "Chargeback table for customer success and finance.",
        ),
        bar_ch(
            22,
            "Output/input token ratio by tenant",
            f"SELECT tenant_id, round(sum(output_tokens)/nullIf(sum(input_tokens),0),3) AS ratio FROM llm_observability.llm_events WHERE {TF} GROUP BY tenant_id ORDER BY ratio DESC LIMIT 15",
            0,
            20,
            10,
            6,
            "High ratio may mean verbose outputs or inefficient prompting.",
        ),
        stat_ch(
            23,
            "Est. cache savings (USD)",
            f"SELECT round(sum(cached_tokens)*0.000003,2) FROM llm_observability.llm_events WHERE {TF}",
            10,
            20,
            4,
            6,
            "Rough $ saved from cached prompt tokens (provider-dependent).",
            "currencyUSD",
        ),
        ts_prom(
            24,
            "Agentic: tool-call success %",
            [
                (
                    'sum(rate(llm_tool_calls_total{outcome="succeeded"}[5m]))/clamp_min(sum(rate(llm_tool_calls_total[5m])),0.001)*100',
                    "success %",
                ),
            ],
            14,
            20,
            10,
            6,
            "Share of tool calls that succeed — agentic workload health.",
            "percent",
        ),
    ],
)

# =============================================================================
# 3. PERFORMANCE & SLO
# =============================================================================
perf_guide = (
    "### How to read this dashboard\n\n"
    "| Metric | Why it matters |\n"
    "|--------|----------------|\n"
    "| **End-to-end latency (p95)** | Worst-case user wait time; primary engineering SLO. |\n"
    "| **TTFT (p95)** | Time until the first token in streaming chat — perceived responsiveness. Target: **< 2s**. |\n"
    "| **Tokens/s** | Generation speed after streaming starts. Low values feel like a slow typer. |\n"
    "| **Inter-token latency** | Smoothness of streaming; spikes feel like stuttering. |\n"
    "| **ms per output token** | Fair latency comparison across models with different output lengths. |\n"
    "| **Context utilization** | How full the context window is; **> 80%** suggests truncation risk. |\n"
    "| **SLO row (bottom)** | Quick red/green health for availability, truncation, latency, TTFT. |\n"
)

performance = dash(
    "llm-perf",
    "Performance & SLO",
    tags=["engineering", "slo"],
    desc="Latency, streaming UX, and service-level indicators for LLM workloads.",
    panels=[
        text_panel(1, AUD_PERF, 0, 0, 24, 2),
        text_panel(2, perf_guide, 0, 2, 24, 4),
        text_panel(3, "#### End-to-end latency", 0, 6, 24, 1),
        ts_prom(
            10,
            "Latency by model — p95 (ms)",
            [
                ("histogram_quantile(0.95, sum by (model, le) (rate(llm_latency_ms_bucket[5m])))", "p95 {{model}}"),
            ],
            0,
            7,
            12,
            7,
            "Focus on p95 lines per model. p50 is available in Explore if needed.",
            "ms",
        ),
        ts_prom(
            11,
            "Latency by model — p50 (ms)",
            [
                ("histogram_quantile(0.50, sum by (model, le) (rate(llm_latency_ms_bucket[5m])))", "p50 {{model}}"),
            ],
            12,
            7,
            12,
            7,
            "Typical (median) experience per model.",
            "ms",
        ),
        text_panel(4, "#### Streaming UX", 0, 14, 24, 1),
        ts_prom(
            20,
            "TTFT by model — p95 (ms)",
            [
                ("histogram_quantile(0.95, sum by (model, le) (rate(llm_ttft_ms_bucket[5m])))", "p95 {{model}}"),
            ],
            0,
            15,
            12,
            6,
            "First-token delay — critical for chat UIs.",
            "ms",
        ),
        ts_prom(
            21,
            "Generation throughput — p50 tokens/s",
            [
                ("histogram_quantile(0.50, sum by (model, le) (rate(llm_tokens_per_second_bucket[5m])))", "{{model}}"),
            ],
            12,
            15,
            12,
            6,
            "Median output tokens per second.",
        ),
        ts_prom(
            22,
            "Inter-token latency — p95 (ms)",
            [
                (
                    "histogram_quantile(0.95, sum by (model, le) (rate(llm_inter_token_latency_ms_bucket[5m])))",
                    "{{model}}",
                ),
            ],
            0,
            21,
            12,
            6,
            "Streaming smoothness.",
            "ms",
        ),
        ts_prom(
            23,
            "Latency p95: streaming vs non-streaming",
            [
                (
                    "histogram_quantile(0.95, sum by (stream, le) (rate(llm_latency_ms_bucket[5m])))",
                    "stream={{stream}}",
                ),
            ],
            12,
            21,
            12,
            6,
            "Compare `stream=true` vs `false`.",
            "ms",
        ),
        text_panel(5, "#### Fair comparison & context pressure", 0, 27, 24, 1),
        table_ch(
            30,
            "ms per output token (by size bucket)",
            f"SELECT multiIf(output_tokens<100,'0-100',output_tokens<500,'100-500',output_tokens<2000,'500-2k','2k+') AS bucket, model, round(avg(total_latency_ms / nullIf(output_tokens, 0)), 2) AS ms_per_token FROM llm_observability.llm_events WHERE {TF} AND status_code=200 AND output_tokens>0 GROUP BY bucket, model ORDER BY bucket, model",
            0,
            28,
            12,
            8,
            "Normalizes latency for long vs short answers.",
        ),
        ts_prom(
            31,
            "Context window utilization — p50",
            [
                (
                    "histogram_quantile(0.50, sum by (model, le) (rate(llm_context_utilization_ratio_bucket[5m])))",
                    "{{model}}",
                ),
            ],
            12,
            28,
            12,
            8,
            "Fraction of model context limit used. Watch models above 0.8.",
            "percentunit",
        ),
        text_panel(6, "#### Service indicators (quick health)", 0, 36, 24, 1),
        stat_prom(
            40,
            "Availability",
            "(1 - sum(rate(llm_errors_total[5m]))/clamp_min(sum(rate(llm_requests_total[5m])),0.001))*100",
            0,
            37,
            6,
            4,
            "Target > 99% successful requests.",
            "percent",
            THR_PCT_GOOD,
        ),
        stat_prom(
            41,
            "Non-truncation rate",
            '(1 - sum(rate(llm_finish_reason_total{reason="length"}[5m]))/clamp_min(sum(rate(llm_finish_reason_total[5m])),0.001))*100',
            6,
            37,
            6,
            4,
            "% completions not ending due to max tokens.",
            "percent",
            THR_PCT_GOOD,
        ),
        stat_prom(
            42,
            "Global p95 latency",
            "histogram_quantile(0.95, sum(rate(llm_latency_ms_bucket[5m])) by (le))",
            12,
            37,
            6,
            4,
            "End-to-end p95 across all models.",
            "ms",
            THR_MS_LAT,
        ),
        stat_prom(
            43,
            "Global p95 TTFT",
            "histogram_quantile(0.95, sum(rate(llm_ttft_ms_bucket[5m])) by (le))",
            18,
            37,
            6,
            4,
            "First-token p95 across all models.",
            "ms",
            THR_MS_TTFT,
        ),
    ],
)

# =============================================================================
# 4. RELIABILITY
# =============================================================================
reliability = dash(
    "llm-reliability",
    "Reliability",
    tags=["sre", "oncall"],
    desc="Errors, throttling, retries, fallbacks, and structured error logs.",
    panels=[
        text_panel(1, AUD_REL, 0, 0, 24, 2),
        text_panel(2, "#### Error signals", 0, 2, 24, 1),
        ts_prom(
            10,
            "Error rate by type",
            [("sum by (type) (rate(llm_errors_total[1m]))", "{{type}}")],
            0,
            3,
            12,
            8,
            "rate_limit, timeout, upstream, etc.",
        ),
        ts_prom(
            11,
            "HTTP 4xx vs 5xx",
            [
                ('sum(rate(llm_requests_total{status=~"4.."}[1m]))', "4xx client/errors"),
                ('sum(rate(llm_requests_total{status=~"5.."}[1m]))', "5xx server/upstream"),
            ],
            12,
            3,
            12,
            8,
        ),
        ts_prom(
            12,
            "Errors by provider",
            [("sum by (provider) (rate(llm_errors_total[1m]))", "{{provider}}")],
            0,
            11,
            12,
            6,
            "openai vs anthropic vs self_hosted reliability.",
        ),
        text_panel(3, "#### Throttling & recovery", 0, 17, 24, 1),
        ts_prom(
            20,
            "429 rate-limit by tenant",
            [('sum by (tenant) (rate(llm_errors_total{type="rate_limit"}[1m]))', "{{tenant}}")],
            0,
            18,
            16,
            8,
            "Which tenants hit quota — prioritize legend with highest rates.",
        ),
        stat_prom(
            21,
            "Retry rate %",
            'sum(rate(llm_attempts_total{attempt_number="2"}[5m]))/clamp_min(sum(rate(llm_attempts_total[5m])),0.001)*100',
            16,
            18,
            4,
            4,
            "% of requests that are retries.",
            "percent",
        ),
        stat_prom(
            22,
            "Fallback activations / min",
            "sum(rate(llm_fallback_activations_total[1m]))*60",
            20,
            18,
            4,
            4,
            "Primary model failed; traffic served by fallback model.",
        ),
        ts_prom(
            23,
            "Fallback paths (from → to)",
            [
                (
                    "sum by (from_model, to_model) (rate(llm_fallback_activations_total[1m]))",
                    "{{from_model}} → {{to_model}}",
                ),
            ],
            0,
            26,
            12,
            6,
        ),
        ts_prom(
            24,
            "Finish reasons over time",
            [("sum by (reason) (rate(llm_finish_reason_total[1m]))", "{{reason}}")],
            12,
            26,
            12,
            6,
            "stop vs length (truncation) vs content_filter vs tool_calls.",
        ),
        {
            "id": 25,
            "type": "logs",
            "title": "Recent errors (Loki)",
            "gridPos": {"h": 8, "w": 24, "x": 0, "y": 32},
            "datasource": {"type": "loki", "uid": "loki"},
            "targets": [loki('{provider=~".+"}')],
            "description": "Structured error events for incident triage. Filter by tenant or model in Explore.",
        },
    ],
)

# =============================================================================
# 5. CAPACITY & OPS
# =============================================================================
capacity = dash(
    "llm-capacity",
    "Capacity & Ops",
    tags=["platform", "capacity"],
    desc="Throughput and saturation by model; demo simulator controls at bottom.",
    panels=[
        text_panel(1, AUD_CAP, 0, 0, 24, 2),
        text_panel(2, "#### Live capacity (by model)", 0, 2, 24, 1),
        stat_prom(
            10,
            "Total token throughput",
            "sum(rate(llm_tokens_total[1m]))",
            0,
            3,
            6,
            4,
            "All models — input + output + cached tokens per second.",
        ),
        stat_prom(
            11,
            "Total cost rate",
            "sum(rate(llm_cost_usd_total[1m]))",
            6,
            3,
            6,
            4,
            "Aggregate USD/s across all models.",
            "currencyUSD",
        ),
        stat_prom(
            12,
            "Total RPS",
            "sum(rate(llm_requests_total[1m]))",
            12,
            3,
            6,
            4,
            "Request rate seen by the metrics pipeline.",
        ),
        ts_prom(
            20,
            "Token throughput by model",
            [
                ("sum by (model) (rate(llm_tokens_total[1m]))", "{{model}} — total"),
                ('sum by (model) (rate(llm_tokens_total{direction="input"}[1m]))', "{{model}} — input"),
                ('sum by (model) (rate(llm_tokens_total{direction="output"}[1m]))', "{{model}} — output"),
            ],
            0,
            7,
            12,
            8,
            "Primary capacity view: tokens/s per model.",
        ),
        ts_prom(
            21,
            "Cost rate by model (USD/s)",
            [("sum by (model) (rate(llm_cost_usd_total[1m]))", "{{model}}")],
            12,
            7,
            12,
            8,
            "currencyUSD",
            "Spend velocity per model.",
        ),
        ts_prom(
            22,
            "Cost per 1k tokens per second (USD)",
            [
                (
                    "sum by (model) (rate(llm_cost_usd_total[1m])) / clamp_min(sum by (model) (rate(llm_tokens_total[1m])), 0.001) * 1000",
                    "{{model}}",
                ),
            ],
            0,
            15,
            12,
            8,
            "currencyUSD",
            "Combines cost and token volume — higher = more expensive per unit throughput.",
        ),
        ts_prom(
            23, "Requests/s by model", [("sum by (model) (rate(llm_requests_total[1m]))", "{{model}}")], 12, 15, 12, 8
        ),
        ts_prom(
            24,
            "Concurrent requests (est.) by model",
            [("llm_concurrent_requests", "{{model}}")],
            0,
            23,
            12,
            6,
            "In-flight estimate per model — saturation signal.",
        ),
        text_panel(4, "#### POC demo: simulator load (not a production KPI)", 0, 29, 24, 1),
        text_panel(
            5,
            "**TARGET_EPS** is the **configured target** event rate for the traffic **simulator** "
            "(`TARGET_EPS` in `docker-compose.yml`, default **2500** events/s).\n\n"
            "| Line | Meaning |\n"
            "|------|--------|\n"
            "| **Target EPS** | What you asked the simulator to generate |\n"
            "| **Actual EPS** | What the simulator actually published to Kafka |\n"
            "| **Pipeline RPS** | What downstream consumers measured |\n\n"
            "Use this to validate the **demo stack** on your machine: if Actual ≈ Target, the pipeline keeps up; "
            "if Actual ≪ Target, the bottleneck is local (CPU/Python). "
            "In production, replace this with autoscaling targets or contracted throughput.",
            0,
            30,
            24,
            3,
        ),
        ts_prom(
            30,
            "Target vs actual vs pipeline RPS",
            [
                ("vector(2500)", "target (configured)"),
                ("rate(simulator_events_produced_total[1m])", "actual simulator EPS"),
                ("sum(rate(llm_requests_total[1m]))", "pipeline RPS"),
            ],
            0,
            33,
            24,
            6,
        ),
    ],
)

FILES = [
    ("01-executive-overview.json", executive),
    ("02-cost-analytics.json", cost),
    ("03-performance-slo.json", performance),
    ("04-reliability.json", reliability),
    ("05-capacity-ops.json", capacity),
]

if __name__ == "__main__":
    for name, d in FILES:
        (OUT / name).write_text(json.dumps(d, indent=2) + "\n")
        print(f"Wrote {OUT / name}")
