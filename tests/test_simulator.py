import random

import pytest
from producer import EventGenerator
from profiles import MODELS, build_tenants, compute_cost
from scenarios import ScenarioManager

WEIGHTS = {
    "models": {m: 1.0 for m in MODELS},
    "regions": {"us-east-1": 1.0, "eu-west-1": 1.0},
    "clients": {"web": 1.0, "api": 1.0},
    "finish": {"stop": 0.9, "length": 0.04, "content_filter": 0.03, "tool_calls": 0.03},
}


def generator(scenarios=None, error_baseline=0.005):
    random.seed(7)
    return EventGenerator(
        tenants=build_tenants(20),
        model_weights=WEIGHTS["models"],
        region_weights=WEIGHTS["regions"],
        client_weights=WEIGHTS["clients"],
        finish_weights=WEIGHTS["finish"],
        scenarios=scenarios or ScenarioManager(),
        error_baseline=error_baseline,
    )


@pytest.mark.parametrize("model", list(MODELS.values()), ids=list(MODELS))
def test_cost_is_never_negative_and_caching_never_costs_more(model):
    for inp, out in [(1000, 200), (50_000, 10), (10, 0)]:
        full = compute_cost(model, inp, out, cached=0)
        for cached in (0, inp // 2, inp):
            cost = compute_cost(model, inp, out, cached)
            assert 0 <= cost <= full + 1e-12


def test_cached_tokens_are_billed_at_the_discounted_price():
    model = MODELS["claude-3.7-sonnet"]
    cost = compute_cost(model, inp=1_000_000, out=0, cached=1_000_000)
    assert cost == pytest.approx(model.price_in_per_mtok * (1 - model.cache_discount))


def test_events_respect_model_limits():
    gen = generator()
    for _ in range(5000):
        e = gen.generate_one()
        assert e["input_tokens"] + e["output_tokens"] <= e["model_context_limit"]
        assert 0 <= e["cached_tokens"] <= e["input_tokens"]
        assert e["cost_usd"] >= 0
        assert (e["status_code"] == 200) == (e["error_type"] is None)


def test_retries_are_new_events_and_fallbacks_point_back():
    scenarios = ScenarioManager()
    scenarios.trigger("provider-outage", "openai", duration=3600)
    gen = generator(scenarios)
    events = [gen.generate_one() for _ in range(5000)]

    assert len({e["event_id"] for e in events}) == len(events)
    retries = [e for e in events if e["attempt_number"] == 2]
    assert retries, "an outage should produce retries"
    for e in retries:
        if e["fallback_from_model"]:
            assert MODELS[e["fallback_from_model"]].fallback_to == e["model"]
