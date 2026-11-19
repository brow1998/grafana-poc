"""Ship error events from Kafka to Loki."""

from __future__ import annotations

import asyncio
import json
import os
import time

import aiohttp
from aiokafka import AIOKafkaConsumer

KAFKA_BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP", "redpanda:9092")
KAFKA_TOPIC = os.getenv("KAFKA_TOPIC", "llm.events")
KAFKA_GROUP = os.getenv("KAFKA_GROUP", "loki-shipper")
LOKI_URL = os.getenv("LOKI_URL", "http://loki:3100/loki/api/v1/push")

BATCH: list[dict] = []
BATCH_MAX = 100
FLUSH_INTERVAL = 2.0


def should_ship(ev: dict) -> bool:
    return ev.get("status_code", 200) >= 400 or ev.get("error_type") is not None


def to_loki_payload(entries: list[dict]) -> dict:
    streams = {}
    for ev in entries:
        labels = (
            f'tenant="{ev["tenant_id"]}",'
            f'model="{ev["model"]}",'
            f'provider="{ev["provider"]}",'
            f'error_type="{ev.get("error_type") or "unknown"}",'
            f'region="{ev["region"]}",'
            f'status="{ev["status_code"]}"'
        )
        key = labels
        if key not in streams:
            streams[key] = {
                "stream": {
                    "tenant": ev["tenant_id"],
                    "model": ev["model"],
                    "provider": ev["provider"],
                    "error_type": ev.get("error_type") or "unknown",
                    "region": ev["region"],
                    "status": str(ev["status_code"]),
                },
                "values": [],
            }
        ts_ns = str(int(time.time() * 1e9))
        line = json.dumps(
            {
                "event_id": ev["event_id"],
                "ts": ev["ts"],
                "tenant_id": ev["tenant_id"],
                "model": ev["model"],
                "status_code": ev["status_code"],
                "error_type": ev.get("error_type"),
                "attempt_number": ev.get("attempt_number"),
                "fallback_from_model": ev.get("fallback_from_model"),
                "input_tokens": ev["input_tokens"],
                "message": f"LLM API error: {ev.get('error_type')} status={ev['status_code']}",
            }
        )
        streams[key]["values"].append([ts_ns, line])
    return {"streams": list(streams.values())}


async def flush(session: aiohttp.ClientSession, batch: list[dict]) -> None:
    if not batch:
        return
    payload = to_loki_payload(batch)
    try:
        async with session.post(LOKI_URL, json=payload) as resp:
            if resp.status >= 300:
                text = await resp.text()
                print(f"Loki push failed {resp.status}: {text[:200]}")
            else:
                print(f"Pushed {len(batch)} log entries to Loki")
    except Exception as e:
        print(f"Loki error: {e}")


async def run() -> None:
    consumer = AIOKafkaConsumer(
        KAFKA_TOPIC,
        bootstrap_servers=KAFKA_BOOTSTRAP,
        group_id=KAFKA_GROUP,
        value_deserializer=lambda m: json.loads(m.decode("utf-8")),
        auto_offset_reset="earliest",
    )
    await consumer.start()
    batch: list[dict] = []
    last_flush = time.time()

    async with aiohttp.ClientSession() as session:
        print(f"Loki shipper started -> {LOKI_URL}")
        try:
            async for msg in consumer:
                ev = msg.value
                if should_ship(ev):
                    batch.append(ev)
                now = time.time()
                if len(batch) >= BATCH_MAX or (batch and now - last_flush >= FLUSH_INTERVAL):
                    await flush(session, batch)
                    batch.clear()
                    last_flush = now
        finally:
            if batch:
                await flush(session, batch)
            await consumer.stop()


if __name__ == "__main__":
    asyncio.run(run())
