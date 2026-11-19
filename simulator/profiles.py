"""Model catalog, tenants, and sampling helpers."""

from __future__ import annotations

import random
from dataclasses import dataclass


@dataclass(frozen=True)
class ModelProfile:
    id: str
    provider: str
    context_limit: int
    price_in_per_mtok: float
    price_out_per_mtok: float
    base_ttft_ms: float
    base_tps: float
    cache_discount: float
    max_concurrent: int
    fallback_to: str | None = None


MODELS: dict[str, ModelProfile] = {
    "gpt-3.5-turbo": ModelProfile(
        id="gpt-3.5-turbo",
        provider="openai",
        context_limit=16385,
        price_in_per_mtok=0.50,
        price_out_per_mtok=1.50,
        base_ttft_ms=120,
        base_tps=80,
        cache_discount=0.0,
        max_concurrent=500,
        fallback_to="gpt-4-turbo",
    ),
    "gpt-4-turbo": ModelProfile(
        id="gpt-4-turbo",
        provider="openai",
        context_limit=128000,
        price_in_per_mtok=10.0,
        price_out_per_mtok=30.0,
        base_ttft_ms=350,
        base_tps=45,
        cache_discount=0.5,
        max_concurrent=200,
        fallback_to="gpt-3.5-turbo",
    ),
    "claude-3.7-sonnet": ModelProfile(
        id="claude-3.7-sonnet",
        provider="anthropic",
        context_limit=200000,
        price_in_per_mtok=3.0,
        price_out_per_mtok=15.0,
        base_ttft_ms=280,
        base_tps=55,
        cache_discount=0.9,
        max_concurrent=180,
        fallback_to="gpt-4-turbo",
    ),
    "llama-3.1-70b": ModelProfile(
        id="llama-3.1-70b",
        provider="self_hosted",
        context_limit=131072,
        price_in_per_mtok=0.60,
        price_out_per_mtok=0.60,
        base_ttft_ms=500,
        base_tps=35,
        cache_discount=0.0,
        max_concurrent=120,
        fallback_to="gpt-3.5-turbo",
    ),
    "text-embedding-3-large": ModelProfile(
        id="text-embedding-3-large",
        provider="openai",
        context_limit=8191,
        price_in_per_mtok=0.13,
        price_out_per_mtok=0.0,
        base_ttft_ms=50,
        base_tps=0,
        cache_discount=0.0,
        max_concurrent=800,
        fallback_to=None,
    ),
}

REGIONS = ["us-east-1", "eu-west-1", "ap-south-1"]
CLIENT_APPS = ["web", "mobile", "api", "sdk-python"]
ENDPOINTS = {
    "chat": "/v1/chat/completions",
    "embed": "/v1/embeddings",
}


@dataclass
class Tenant:
    id: str
    tier: str
    weight: float
    budget_usd_month: float
    signup_week: int


def build_tenants(count: int = 50) -> list[Tenant]:
    tiers = ["enterprise"] * 8 + ["pro"] * 17 + ["free"] * (count - 25)
    random.shuffle(tiers)
    tenants = []
    for i in range(count):
        tier = tiers[i] if i < len(tiers) else "free"
        zipf_weight = 1.0 / ((i + 1) ** 0.8)
        budget = {"enterprise": 50000, "pro": 5000, "free": 200}[tier]
        tenants.append(
            Tenant(
                id=f"tnt_{i:03d}",
                tier=tier,
                weight=zipf_weight,
                budget_usd_month=budget,
                signup_week=max(1, 52 - (i % 52)),
            )
        )
    return tenants


def weighted_choice(weights: dict[str, float]) -> str:
    items = list(weights.keys())
    probs = [weights[k] for k in items]
    return random.choices(items, weights=probs, k=1)[0]


def sample_tokens(model: ModelProfile, long_prompt: bool = False) -> tuple[int, int]:
    if model.id == "text-embedding-3-large":
        inp = random.randint(50, 2000)
        return inp, 0
    if long_prompt:
        inp = int(model.context_limit * random.uniform(0.7, 0.85))
    else:
        inp = max(10, int(random.lognormvariate(6.5, 0.8)))
        inp = min(inp, model.context_limit // 2)
    ratio = random.uniform(0.15, 0.6)
    out = max(1, int(inp * ratio * random.uniform(0.5, 1.5)))
    out = min(out, model.context_limit - inp)
    return inp, out


def compute_cost(model: ModelProfile, inp: int, out: int, cached: int) -> float:
    """USD for one request. Cached input tokens are billed at the discounted input price."""
    cached = min(max(cached, 0), inp)
    fresh_in = inp - cached
    return (
        fresh_in * model.price_in_per_mtok
        + cached * model.price_in_per_mtok * (1 - model.cache_discount)
        + out * model.price_out_per_mtok
    ) / 1_000_000
