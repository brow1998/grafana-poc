"""LLM API traffic simulator with HTTP control plane."""
from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path

import yaml
from aiohttp import web
from prometheus_client import Counter, Gauge, generate_latest, CONTENT_TYPE_LATEST

from producer import EventGenerator, create_producer, diurnal_multiplier
from profiles import build_tenants
from scenarios import ScenarioManager

EVENTS_PRODUCED = Counter("simulator_events_produced_total", "Events sent to Kafka")
TARGET_EPS = Gauge("simulator_target_eps", "Configured target events per second")
ACTUAL_EPS = Gauge("simulator_actual_eps", "Measured events per second")


def load_config() -> dict:
    path = Path(__file__).parent / "config.yaml"
    with open(path) as f:
        cfg = yaml.safe_load(f)
    cfg["target_eps"] = int(os.getenv("TARGET_EPS", cfg.get("target_eps", 2500)))
    cfg["workers"] = int(os.getenv("WORKERS", cfg.get("workers", 4)))
    cfg["http_port"] = int(os.getenv("HTTP_PORT", cfg.get("http_port", 8080)))
    cfg["kafka"]["bootstrap"] = os.getenv("KAFKA_BOOTSTRAP", cfg["kafka"]["bootstrap"])
    cfg["kafka"]["topic"] = os.getenv("KAFKA_TOPIC", cfg["kafka"]["topic"])
    return cfg


async def worker_loop(
    worker_id: int,
    generator: EventGenerator,
    producer,
    topic: str,
    eps_share: float,
    stop: asyncio.Event,
    stats: dict,
) -> None:
    interval = 1.0 / max(eps_share, 1)
    batch = []
    batch_size = 50
    while not stop.is_set():
        mult = diurnal_multiplier()
        effective_eps = eps_share * mult
        interval = 1.0 / max(effective_eps, 1)
        for _ in range(batch_size):
            batch.append(generator.generate_one())
        for ev in batch:
            await producer.send(topic, ev)
            EVENTS_PRODUCED.inc()
            stats["count"] += 1
        await producer.flush()
        batch.clear()
        # Pace to target EPS share (batch already amortizes overhead)
        await asyncio.sleep(max(0, (batch_size / max(eps_share * mult, 1)) - 0.001))


async def stats_reporter(stats: dict, stop: asyncio.Event) -> None:
    while not stop.is_set():
        await asyncio.sleep(5)
        count = stats["count"]
        elapsed = time.time() - stats["window_start"]
        if elapsed > 0:
            ACTUAL_EPS.set(count / elapsed)
        stats["count"] = 0
        stats["window_start"] = time.time()


def make_app(scenarios: ScenarioManager, cfg: dict) -> web.Application:
    app = web.Application()
    app["scenarios"] = scenarios
    app["cfg"] = cfg

    async def health(_):
        return web.json_response({"status": "ok"})

    async def metrics(_):
        # aiohttp rejects charset in content_type; prometheus_client includes it
        ct = CONTENT_TYPE_LATEST.split(";")[0].strip()
        return web.Response(body=generate_latest(), content_type=ct)

    async def trigger_incident(request: web.Request):
        body = await request.json()
        name = body.get("scenario") or body.get("name")
        target = body.get("target")
        duration = float(body.get("duration_sec", 120))
        if not name:
            return web.json_response({"error": "scenario required"}, status=400)
        result = scenarios.trigger(name, target=target, duration=duration)
        return web.json_response(result)

    async def list_scenarios(_):
        return web.json_response({"active": scenarios.list_active()})

    app.router.add_get("/health", health)
    app.router.add_get("/metrics", metrics)
    app.router.add_post("/scenarios/incident", trigger_incident)
    app.router.add_get("/scenarios", list_scenarios)
    return app


async def main() -> None:
    cfg = load_config()
    scenarios = ScenarioManager()
    tenants = build_tenants(cfg.get("tenant_count", 50))
    generator = EventGenerator(
        tenants=tenants,
        model_weights=cfg["model_weights"],
        region_weights=cfg["regions"],
        client_weights=cfg["client_apps"],
        finish_weights=cfg["finish_reason"],
        scenarios=scenarios,
        error_baseline=cfg.get("error_rate_baseline", 0.005),
    )

    producer = await create_producer(cfg["kafka"]["bootstrap"], cfg["kafka"]["topic"])
    await producer.start()

    stop = asyncio.Event()
    stats = {"count": 0, "window_start": time.time()}
    workers = cfg["workers"]
    eps_per_worker = cfg["target_eps"] / workers
    TARGET_EPS.set(cfg["target_eps"])

    tasks = [
        asyncio.create_task(worker_loop(i, generator, producer, cfg["kafka"]["topic"], eps_per_worker, stop, stats))
        for i in range(workers)
    ]
    tasks.append(asyncio.create_task(stats_reporter(stats, stop)))

    app = make_app(scenarios, cfg)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", cfg["http_port"])
    await site.start()
    print(f"Simulator running: {cfg['target_eps']} eps, {workers} workers, port {cfg['http_port']}")

    try:
        await asyncio.Future()
    except asyncio.CancelledError:
        pass
    finally:
        stop.set()
        await producer.stop()
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
