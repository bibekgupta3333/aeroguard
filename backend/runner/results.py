from __future__ import annotations

from typing import TypedDict


class DecisionMetrics(TypedDict):
    validator_rejections: int
    deadline_misses: int
    unsupported_assumptions: int
    unnecessary_takeovers: int
    fallback_uses: int
    valid_proposals: int
    watchdog_activations: int
    adapter_rejections: int


class RunResult(TypedDict):
    run_id: str
    scenario_id: str
    mode: str
    model_version: str | None
    seed: int
    outcome: str
    landed_site: str | None
    safe_landing: bool
    correct_decision: bool
    decision: str | None
    plan_id: str | None
    sim_seconds: float
    latencies_ms: list[float]
    metrics: DecisionMetrics
