#!/usr/bin/env python3
"""Seed ClickHouse with ~30 minutes of historical LLM events."""

from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

# Allow importing simulator modules
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "simulator"))

import clickhouse_connect
from producer import EventGenerator
from profiles import build_tenants
from scenarios import ScenarioManager

COLUMNS = [
    "event_id",
    "ts",
    "tenant_id",
    "tenant_tier",
    "user_id",
    "api_key_id",
    "model",
    "model_context_limit",
    "provider",
    "endpoint",
    "region",
    "status_code",
    "error_type",
    "input_tokens",
    "output_tokens",
    "cached_tokens",
    "ttft_ms",
    "total_latency_ms",
    "tokens_per_second",
    "inter_token_latency_ms_p95",
    "cost_usd",
    "stream",
    "finish_reason",
    "tool_calls_count",
    "tool_calls_succeeded",
    "attempt_number",
    "fallback_from_model",
    "client_app",
]

MODEL_WEIGHTS = {
    "gpt-3.5-turbo": 0.40,
    "gpt-4-turbo": 0.25,
    "claude-3.7-sonnet": 0.15,
    "llama-3.1-70b": 0.12,
    "text-embedding-3-large": 0.08,
}
REGIONS = {"us-east-1": 0.55, "eu-west-1": 0.30, "ap-south-1": 0.15}
CLIENT_APPS = {"web": 0.30, "mobile": 0.15, "api": 0.35, "sdk-python": 0.20}
FINISH = {"stop": 0.92, "length": 0.04, "content_filter": 0.015, "tool_calls": 0.025}


def parse_row(raw: dict, ts: datetime) -> list:
    return [
        raw["event_id"],
        ts,
        raw["tenant_id"],
        raw["tenant_tier"],
        raw["user_id"],
        raw["api_key_id"],
        raw["model"],
        raw["model_context_limit"],
        raw["provider"],
        raw["endpoint"],
        raw["region"],
        raw["status_code"],
        raw.get("error_type"),
        raw["input_tokens"],
        raw["output_tokens"],
        raw["cached_tokens"],
        raw["ttft_ms"],
        raw["total_latency_ms"],
        raw["tokens_per_second"],
        raw["inter_token_latency_ms_p95"],
        raw["cost_usd"],
        1 if raw.get("stream") else 0,
        raw.get("finish_reason", "stop"),
        raw.get("tool_calls_count", 0),
        raw.get("tool_calls_succeeded", 0),
        raw.get("attempt_number", 1),
        raw.get("fallback_from_model"),
        raw["client_app"],
    ]


def main() -> None:
    host = sys.argv[1] if len(sys.argv) > 1 else "localhost"
    minutes = int(sys.argv[2]) if len(sys.argv) > 2 else 30
    eps = int(sys.argv[3]) if len(sys.argv) > 3 else 800

    client = clickhouse_connect.get_client(host=host, port=8123, database="llm_observability")
    gen = EventGenerator(
        tenants=build_tenants(50),
        model_weights=MODEL_WEIGHTS,
        region_weights=REGIONS,
        client_weights=CLIENT_APPS,
        finish_weights=FINISH,
        scenarios=ScenarioManager(),
    )

    # Seeding twice would double the history (and every materialized view built on it). If the
    # first half of the window already has events, it was seeded or the stack has been running
    # long enough to have its own history.
    half = max(minutes // 2, 1)
    older = client.query(f"SELECT count() FROM llm_events WHERE ts < now() - INTERVAL {half} MINUTE").result_rows[0][0]
    if older:
        print(f"History already present ({older} events older than {half} minutes); nothing to seed.")
        return

    end = datetime.now(UTC)
    start = end - timedelta(minutes=minutes)
    total_events = minutes * 60 * eps
    print(f"Seeding {total_events} events from {start} to {end} -> {host}:8123")

    batch: list[list] = []
    batch_size = 5000
    inserted = 0

    for i in range(total_events):
        frac = i / max(total_events - 1, 1)
        ts = start + (end - start) * frac
        ev = gen.generate_one()
        batch.append(parse_row(ev, ts))
        if len(batch) >= batch_size:
            client.insert("llm_events", batch, column_names=COLUMNS)
            inserted += len(batch)
            print(f"  inserted {inserted}/{total_events}")
            batch.clear()

    if batch:
        client.insert("llm_events", batch, column_names=COLUMNS)
        inserted += len(batch)

    print(f"Done. Inserted {inserted} rows.")


if __name__ == "__main__":
    main()
