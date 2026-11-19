"""Kafka consumer exposing Prometheus metrics for LLM observability."""

from __future__ import annotations

import asyncio
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

from aiokafka import AIOKafkaConsumer
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    REGISTRY,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)

KAFKA_BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP", "redpanda:9092")
KAFKA_TOPIC = os.getenv("KAFKA_TOPIC", "llm.events")
KAFKA_GROUP = os.getenv("KAFKA_GROUP", "prom-exporter")
METRICS_PORT = int(os.getenv("METRICS_PORT", "8000"))

REQUESTS = Counter(
    "llm_requests_total",
    "Total LLM API requests",
    ["tenant", "model", "provider", "status"],
)
TOKENS = Counter(
    "llm_tokens_total",
    "Token usage",
    ["direction", "model", "provider"],
)
COST = Counter(
    "llm_cost_usd_total",
    "Accumulated cost USD",
    ["tenant", "model", "provider"],
)
LATENCY = Histogram(
    "llm_latency_ms",
    "End-to-end latency ms",
    ["model", "stream"],
    buckets=(50, 100, 250, 500, 1000, 2500, 5000, 10000, 30000, 60000),
)
TTFT = Histogram(
    "llm_ttft_ms",
    "Time to first token ms",
    ["model", "stream"],
    buckets=(20, 50, 100, 200, 350, 500, 1000, 2000, 5000),
)
TPS = Histogram(
    "llm_tokens_per_second",
    "Generation throughput",
    ["model"],
    buckets=(5, 10, 20, 35, 50, 80, 120, 200),
)
INTER_TOKEN = Histogram(
    "llm_inter_token_latency_ms",
    "Inter-token latency p95 per request",
    ["model"],
    buckets=(5, 10, 20, 35, 50, 80, 120, 200),
)
CONTEXT_UTIL = Histogram(
    "llm_context_utilization_ratio",
    "Context window utilization",
    ["model"],
    buckets=(0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0),
)
ERRORS = Counter(
    "llm_errors_total",
    "Errors by type",
    ["type", "provider", "region"],
)
FINISH_REASON = Counter(
    "llm_finish_reason_total",
    "Finish reason distribution",
    ["reason", "model"],
)
TOOL_CALLS = Counter(
    "llm_tool_calls_total",
    "Tool call outcomes",
    ["model", "outcome"],
)
ATTEMPTS = Counter(
    "llm_attempts_total",
    "Request attempts",
    ["attempt_number"],
)
FALLBACK = Counter(
    "llm_fallback_activations_total",
    "Fallback activations",
    ["from_model", "to_model"],
)
CONCURRENT = Gauge(
    "llm_concurrent_requests",
    "Simulated in-flight requests",
    ["model"],
)

_inflight: dict[str, int] = {}


def process_event(ev: dict) -> None:
    tenant = ev["tenant_id"]
    model = ev["model"]
    provider = ev["provider"]
    region = ev["region"]
    status = str(ev["status_code"])
    stream = "true" if ev.get("stream") else "false"

    REQUESTS.labels(tenant=tenant, model=model, provider=provider, status=status).inc()
    TOKENS.labels(direction="input", model=model, provider=provider).inc(ev["input_tokens"])
    TOKENS.labels(direction="output", model=model, provider=provider).inc(ev["output_tokens"])
    TOKENS.labels(direction="cached", model=model, provider=provider).inc(ev.get("cached_tokens", 0))
    COST.labels(tenant=tenant, model=model, provider=provider).inc(ev.get("cost_usd", 0))

    attempt = str(ev.get("attempt_number", 1))
    ATTEMPTS.labels(attempt_number=attempt).inc()

    if ev.get("fallback_from_model"):
        FALLBACK.labels(from_model=ev["fallback_from_model"], to_model=model).inc()

    if ev["status_code"] >= 400 or ev.get("error_type"):
        err_type = ev.get("error_type") or f"http_{ev['status_code']}"
        ERRORS.labels(type=err_type, provider=provider, region=region).inc()
        return

    FINISH_REASON.labels(reason=ev.get("finish_reason", "stop"), model=model).inc()
    LATENCY.labels(model=model, stream=stream).observe(ev["total_latency_ms"])
    TTFT.labels(model=model, stream=stream).observe(ev.get("ttft_ms", 0))
    if ev.get("tokens_per_second", 0) > 0:
        TPS.labels(model=model).observe(ev["tokens_per_second"])
    if ev.get("inter_token_latency_ms_p95", 0) > 0:
        INTER_TOKEN.labels(model=model).observe(ev["inter_token_latency_ms_p95"])

    ctx_limit = ev.get("model_context_limit", 0)
    if ctx_limit > 0:
        util = (ev["input_tokens"] + ev["output_tokens"]) / ctx_limit
        CONTEXT_UTIL.labels(model=model).observe(min(util, 1.0))

    tc = ev.get("tool_calls_count", 0)
    ts = ev.get("tool_calls_succeeded", 0)
    if tc > 0:
        TOOL_CALLS.labels(model=model, outcome="succeeded").inc(ts)
        TOOL_CALLS.labels(model=model, outcome="failed").inc(tc - ts)

    _inflight[model] = _inflight.get(model, 0) + 1
    if _inflight[model] > 0 and ev["total_latency_ms"] > 0:
        decay = max(1, int(ev["total_latency_ms"] / 500))
        _inflight[model] = max(0, _inflight[model] - decay + 1)
    CONCURRENT.labels(model=model).set(_inflight[model])


class MetricsHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path in ("/metrics", "/"):
            self.send_response(200)
            self.send_header("Content-Type", CONTENT_TYPE_LATEST)
            self.end_headers()
            self.wfile.write(generate_latest(REGISTRY))
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, format, *args):
        pass


async def consume_loop() -> None:
    consumer = AIOKafkaConsumer(
        KAFKA_TOPIC,
        bootstrap_servers=KAFKA_BOOTSTRAP,
        group_id=KAFKA_GROUP,
        value_deserializer=lambda m: json.loads(m.decode("utf-8")),
        auto_offset_reset="earliest",
    )
    await consumer.start()
    print(f"Prom exporter consuming {KAFKA_TOPIC}")
    try:
        async for msg in consumer:
            process_event(msg.value)
    finally:
        await consumer.stop()


def run_http():
    server = HTTPServer(("0.0.0.0", METRICS_PORT), MetricsHandler)
    print(f"Metrics on :{METRICS_PORT}")
    server.serve_forever()


async def main():
    await asyncio.gather(
        consume_loop(),
        asyncio.to_thread(run_http),
    )


if __name__ == "__main__":
    asyncio.run(main())
