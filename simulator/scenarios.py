"""Injectable incident scenarios for live demos."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class ActiveScenario:
    name: str
    target: Optional[str] = None
    started_at: float = field(default_factory=time.time)
    duration_sec: float = 120.0
    multiplier: float = 3.0

    def is_active(self) -> bool:
        return time.time() - self.started_at < self.duration_sec


class ScenarioManager:
    def __init__(self) -> None:
        self._active: list[ActiveScenario] = []

    def trigger(self, name: str, target: Optional[str] = None, duration: float = 120.0) -> dict:
        scenario = ActiveScenario(name=name, target=target, duration_sec=duration)
        self._active.append(scenario)
        self._prune()
        return {"status": "triggered", "scenario": name, "target": target, "duration_sec": duration}

    def _prune(self) -> None:
        self._active = [s for s in self._active if s.is_active()]

    def latency_multiplier(self, model: str) -> float:
        self._prune()
        for s in self._active:
            if s.name == "latency-spike" and (s.target is None or s.target == model):
                return s.multiplier
        return 1.0

    def rate_limit_boost(self, tenant_id: str) -> float:
        self._prune()
        for s in self._active:
            if s.name == "rate-limit-storm" and (s.target is None or s.target == tenant_id):
                return 15.0
        return 1.0

    def truncation_boost(self, model: str) -> float:
        self._prune()
        for s in self._active:
            if s.name == "truncation-surge" and (s.target is None or s.target == model):
                return 8.0
        return 1.0

    def content_filter_boost(self) -> float:
        self._prune()
        for s in self._active:
            if s.name == "content-filter-spike":
                return 10.0
        return 1.0

    def provider_outage(self, provider: str) -> bool:
        self._prune()
        for s in self._active:
            if s.name == "provider-outage" and (s.target is None or s.target == provider):
                return True
        return False

    def context_bomb_rate(self) -> float:
        self._prune()
        for s in self._active:
            if s.name == "context-bomb":
                return 0.25
        return 0.02

    def list_active(self) -> list[dict]:
        self._prune()
        return [
            {
                "name": s.name,
                "target": s.target,
                "remaining_sec": max(0, s.duration_sec - (time.time() - s.started_at)),
            }
            for s in self._active
        ]
