"""Kafka consumer batching inserts into ClickHouse.

Offsets are committed only after ClickHouse accepts a batch, so a crash replays the batch
instead of losing it (at-least-once).
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime

import clickhouse_connect
from aiokafka import AIOKafkaConsumer

KAFKA_BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP", "redpanda:9092")
KAFKA_TOPIC = os.getenv("KAFKA_TOPIC", "llm.events")
KAFKA_GROUP = os.getenv("KAFKA_GROUP", "ch-writers")
CH_HOST = os.getenv("CLICKHOUSE_HOST", "clickhouse")
CH_PORT = int(os.getenv("CLICKHOUSE_PORT", "8123"))
BATCH_SIZE = int(os.getenv("BATCH_SIZE", "5000"))
FLUSH_INTERVAL = float(os.getenv("FLUSH_INTERVAL_SEC", "1"))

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


def parse_event(raw: dict) -> list:
    ts = raw["ts"].replace("Z", "+00:00")
    if ts.endswith("+00:00"):
        dt = datetime.fromisoformat(ts)
    else:
        dt = datetime.fromisoformat(ts)
    return [
        raw["event_id"],
        dt,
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


async def run() -> None:
    client = clickhouse_connect.get_client(host=CH_HOST, port=CH_PORT, database="llm_observability")
    consumer = AIOKafkaConsumer(
        KAFKA_TOPIC,
        bootstrap_servers=KAFKA_BOOTSTRAP,
        group_id=KAFKA_GROUP,
        value_deserializer=lambda m: json.loads(m.decode("utf-8")),
        auto_offset_reset="earliest",
        max_poll_records=BATCH_SIZE,
        enable_auto_commit=False,
    )
    await consumer.start()
    print(f"ClickHouse writer started: {KAFKA_TOPIC} -> {CH_HOST}:{CH_PORT}")

    buffer: list[list] = []
    last_flush = time.time()

    try:
        async for msg in consumer:
            buffer.append(parse_event(msg.value))
            now = time.time()
            if len(buffer) >= BATCH_SIZE or (now - last_flush) >= FLUSH_INTERVAL:
                client.insert("llm_events", buffer, column_names=COLUMNS)
                await consumer.commit()  # only after ClickHouse has the rows
                print(f"Inserted {len(buffer)} rows")
                buffer.clear()
                last_flush = now
    finally:
        if buffer:
            client.insert("llm_events", buffer, column_names=COLUMNS)
            await consumer.commit()
        await consumer.stop()


if __name__ == "__main__":
    import asyncio

    asyncio.run(run())
