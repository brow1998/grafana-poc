"""Event generation and Kafka production."""

from __future__ import annotations

import json
import math
import random
import uuid
from datetime import UTC, datetime

from aiokafka import AIOKafkaProducer
from profiles import (
    ENDPOINTS,
    MODELS,
    Tenant,
    compute_cost,
    sample_tokens,
    weighted_choice,
)
from scenarios import ScenarioManager


def diurnal_multiplier() -> float:
    """Sinusoidal daily pattern: peak ~14:00 UTC, trough ~04:00."""
    hour = datetime.now(UTC).hour + datetime.now(UTC).minute / 60.0
    return 0.6 + 0.4 * math.sin((hour - 6) * math.pi / 12)


class EventGenerator:
    def __init__(
        self,
        tenants: list[Tenant],
        model_weights: dict[str, float],
        region_weights: dict[str, float],
        client_weights: dict[str, float],
        finish_weights: dict[str, float],
        scenarios: ScenarioManager,
        error_baseline: float = 0.005,
    ) -> None:
        self.tenants = tenants
        self.tenant_weights = [t.weight for t in tenants]
        self.model_weights = model_weights
        self.region_weights = region_weights
        self.client_weights = client_weights
        self.finish_weights = finish_weights
        self.scenarios = scenarios
        self.error_baseline = error_baseline
        self._pending_retries: list[dict] = []

    def _pick_tenant(self) -> Tenant:
        return random.choices(self.tenants, weights=self.tenant_weights, k=1)[0]

    def _pick_finish_reason(self, model: str, client_app: str) -> str:
        w = dict(self.finish_weights)
        if self.scenarios.truncation_boost(model) > 1:
            w["length"] = w.get("length", 0.04) * self.scenarios.truncation_boost(model)
        if self.scenarios.content_filter_boost() > 1:
            w["content_filter"] = w.get("content_filter", 0.015) * self.scenarios.content_filter_boost()
        if client_app in ("api", "sdk-python"):
            w["tool_calls"] = w.get("tool_calls", 0.025) * 2
        total = sum(w.values())
        probs = [w[k] / total for k in w]
        return random.choices(list(w.keys()), weights=probs, k=1)[0]

    def generate_one(self) -> dict:
        if self._pending_retries and random.random() < 0.7:
            base = dict(self._pending_retries.pop(0))  # a new event, not a mutation of the failed one
            base["attempt_number"] = 2
            base["event_id"] = str(uuid.uuid4())
            base["ts"] = datetime.now(UTC).isoformat()
            if random.random() < 0.85:
                base["status_code"] = 200
                base["error_type"] = None
            else:
                model = MODELS[base["model"]]
                if model.fallback_to and random.random() < 0.5:
                    base["fallback_from_model"] = base["model"]
                    base["model"] = model.fallback_to
                    fb = MODELS[model.fallback_to]
                    base["provider"] = fb.provider
                    base["model_context_limit"] = fb.context_limit
                    base["status_code"] = 200
                    base["error_type"] = None
            return base

        tenant = self._pick_tenant()
        model_id = weighted_choice(self.model_weights)
        model = MODELS[model_id]
        region = weighted_choice(self.region_weights)
        client_app = weighted_choice(self.client_weights)
        long_prompt = random.random() < self.scenarios.context_bomb_rate()
        inp, out = sample_tokens(model, long_prompt=long_prompt)

        provider = model.provider
        if self.scenarios.provider_outage(provider):
            status_code = random.choice([502, 503, 504])
            error_type = "upstream"
            finish_reason = "stop"
            ttft_ms = 0.0
            total_latency_ms = random.uniform(500, 2000)
            tps = 0.0
            inter_token_p95 = 0.0
            cached = 0
            cost = 0.0
            tool_calls_count = 0
            tool_calls_succeeded = 0
            attempt_number = 1
            fallback_from = None
            stream = False
            if random.random() < 0.7:
                self._pending_retries.append(
                    self._build_event_dict(
                        tenant,
                        model,
                        region,
                        client_app,
                        inp,
                        out,
                        status_code,
                        error_type,
                        finish_reason,
                        ttft_ms,
                        total_latency_ms,
                        tps,
                        inter_token_p95,
                        cached,
                        cost,
                        tool_calls_count,
                        tool_calls_succeeded,
                        1,
                        None,
                        stream,
                    )
                )
            return self._build_event_dict(
                tenant,
                model,
                region,
                client_app,
                inp,
                out,
                status_code,
                error_type,
                finish_reason,
                ttft_ms,
                total_latency_ms,
                tps,
                inter_token_p95,
                cached,
                cost,
                tool_calls_count,
                tool_calls_succeeded,
                attempt_number,
                fallback_from,
                stream,
            )

        rate_boost = self.scenarios.rate_limit_boost(tenant.id)
        err_prob = self.error_baseline * rate_boost
        if random.random() < err_prob:
            status_code = 429 if random.random() < 0.7 else random.choice([400, 408, 500])
            error_type = {429: "rate_limit", 400: "context_length", 408: "timeout", 500: "upstream"}[status_code]
            ev = self._build_event_dict(
                tenant,
                model,
                region,
                client_app,
                inp,
                out,
                status_code,
                error_type,
                "stop",
                0,
                random.uniform(50, 500),
                0,
                0,
                0,
                0,
                0,
                0,
                1,
                None,
                False,
            )
            if status_code in (408, 500, 502, 503) and random.random() < 0.7:
                self._pending_retries.append(ev)
            return ev

        lat_mult = self.scenarios.latency_multiplier(model.id)
        stream = model.id != "text-embedding-3-large" and random.random() < 0.75
        finish_reason = self._pick_finish_reason(model.id, client_app)
        if finish_reason == "length":
            out = max(1, int(model.context_limit * 0.95) - inp)

        ttft_ms = model.base_ttft_ms * lat_mult * random.lognormvariate(0, 0.25)
        gen_time = out / max(model.base_tps, 1) * 1000 * lat_mult * random.uniform(0.8, 1.4)
        total_latency_ms = ttft_ms + gen_time + random.uniform(10, 100)
        tps = out / (gen_time / 1000) if gen_time > 0 else 0
        inter_token_p95 = (gen_time / max(out, 1)) * random.uniform(0.8, 1.5) if out > 0 else 0

        cached = 0
        if model.cache_discount > 0 and tenant.tier == "enterprise":
            cached = int(inp * random.uniform(0.1, 0.6)) if random.random() < 0.4 else 0
        elif model.provider == "anthropic" and tenant.tier == "pro":
            cached = int(inp * random.uniform(0.05, 0.3)) if random.random() < 0.25 else 0

        cost = compute_cost(model, inp, out, cached)
        tool_calls_count = 0
        tool_calls_succeeded = 0
        if finish_reason == "tool_calls":
            tool_calls_count = random.randint(1, 5)
            tool_calls_succeeded = sum(1 for _ in range(tool_calls_count) if random.random() < 0.85)

        return self._build_event_dict(
            tenant,
            model,
            region,
            client_app,
            inp,
            out,
            200,
            None,
            finish_reason,
            ttft_ms,
            total_latency_ms,
            tps,
            inter_token_p95,
            cached,
            cost,
            tool_calls_count,
            tool_calls_succeeded,
            1,
            None,
            stream,
        )

    def _build_event_dict(
        self,
        tenant,
        model,
        region,
        client_app,
        inp,
        out,
        status_code,
        error_type,
        finish_reason,
        ttft_ms,
        total_latency_ms,
        tps,
        inter_token_p95,
        cached,
        cost,
        tool_calls_count,
        tool_calls_succeeded,
        attempt_number,
        fallback_from,
        stream,
    ) -> dict:
        endpoint = ENDPOINTS["embed"] if model.id == "text-embedding-3-large" else ENDPOINTS["chat"]
        return {
            "event_id": str(uuid.uuid4()),
            "ts": datetime.now(UTC).isoformat(),
            "tenant_id": tenant.id,
            "tenant_tier": tenant.tier,
            "user_id": f"usr_{random.randint(1, 500):04d}",
            "api_key_id": f"key_{tenant.id[-3:]}_{random.randint(1, 20)}",
            "model": model.id,
            "model_context_limit": model.context_limit,
            "provider": model.provider,
            "endpoint": endpoint,
            "region": region,
            "status_code": status_code,
            "error_type": error_type,
            "input_tokens": inp,
            "output_tokens": out,
            "cached_tokens": cached,
            "ttft_ms": round(ttft_ms, 2),
            "total_latency_ms": round(total_latency_ms, 2),
            "tokens_per_second": round(tps, 2),
            "inter_token_latency_ms_p95": round(inter_token_p95, 2),
            "cost_usd": round(cost, 8),
            "stream": stream,
            "finish_reason": finish_reason,
            "tool_calls_count": tool_calls_count,
            "tool_calls_succeeded": tool_calls_succeeded,
            "attempt_number": attempt_number,
            "fallback_from_model": fallback_from,
            "client_app": client_app,
        }


async def create_producer(bootstrap: str, topic: str) -> AIOKafkaProducer:
    return AIOKafkaProducer(
        bootstrap_servers=bootstrap,
        value_serializer=lambda v: json.dumps(v).encode("utf-8"),
        compression_type="gzip",
        linger_ms=20,
        acks=1,
    )
