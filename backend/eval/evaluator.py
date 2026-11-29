from __future__ import annotations

from statistics import median
from typing import Any

from backend.runner.manager import RunManager

# ---------- pure functions ----------


def metrics_for(results: list[dict[str, Any]]) -> dict[str, Any]:
    outcomes = [record for record in results if "error" not in record]
    latencies = [value for record in outcomes for value in record["latencies_ms"]]
    names = (
        "unnecessary_takeovers",
        "unsupported_assumptions",
        "validator_rejections",
        "deadline_misses",
        "fallback_uses",
        "valid_proposals",
    )
    return {
        "total_runs": len(outcomes),
        "correct_decision_rate": (
            sum(record["correct_decision"] for record in outcomes) / len(outcomes)
            if outcomes
            else None
        ),
        "safe_landings": sum(record["safe_landing"] for record in outcomes),
        "median_latency_ms": median(latencies) if latencies else None,
        **{name: sum(record["metrics"][name] for record in outcomes) for name in names},
    }


class Evaluator:
    def __init__(self, manager: RunManager) -> None:
        self._manager = manager

    async def evaluate(self, modes: list[str], scenario_ids: list[str]) -> dict[str, Any]:
        results = []
        for mode in modes:
            for scenario_id in scenario_ids:
                try:
                    runner = await self._manager.create(scenario_id, mode, 1)
                    results.append(await runner.run(headless=True))
                except (OSError, ValueError) as error:
                    results.append({"scenario_id": scenario_id, "mode": mode, "error": str(error)})
        return {
            "metrics": {
                mode: metrics_for([record for record in results if record["mode"] == mode])
                for mode in modes
            },
            "results": results,
        }
