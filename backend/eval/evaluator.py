from __future__ import annotations

from collections.abc import Callable
from statistics import median
from typing import Protocol, TypedDict

from backend.runner.manager import RunManager
from backend.runner.results import RunResult


class EvaluationReservation(Protocol):
    def claim(self, run_id: str) -> None: ...
    def release(self) -> None: ...


class EvalError(TypedDict):
    scenario_id: str
    mode: str
    error: str


class EvalReport(TypedDict):
    metrics: dict[str, dict[str, int | float | None]]
    results: list[RunResult | EvalError]


# ---------- pure functions ----------


def metrics_for(results: list[RunResult | EvalError]) -> dict[str, int | float | None]:
    outcomes = [record for record in results if "error" not in record]
    latencies = [value for record in outcomes for value in record["latencies_ms"]]
    totals = dict.fromkeys(
        (
            "unnecessary_takeovers",
            "unsupported_assumptions",
            "validator_rejections",
            "deadline_misses",
            "fallback_uses",
            "valid_proposals",
            "watchdog_activations",
            "adapter_rejections",
        ),
        0,
    )
    for record in outcomes:
        for key, value in record["metrics"].items():
            totals[key] += value
    return {
        "total_runs": len(results),
        "completed_runs": len(outcomes),
        "errored_runs": len(results) - len(outcomes),
        "correct_decision_rate": (
            sum(record["correct_decision"] for record in outcomes) / len(results)
            if results
            else None
        ),
        "safe_landings": sum(record["safe_landing"] for record in outcomes),
        "median_latency_ms": median(latencies) if latencies else None,
        **totals,
    }


class Evaluator:
    def __init__(self, manager: RunManager) -> None:
        self._manager = manager

    async def evaluate(
        self,
        modes: list[str],
        scenario_ids: list[str],
        *,
        admission: Callable[[], EvaluationReservation] | None = None,
        finish: Callable[[str], None] | None = None,
    ) -> EvalReport:
        results: list[RunResult | EvalError] = []
        for mode in modes:
            for scenario_id in scenario_ids:
                reservation = admission() if admission is not None else None
                runner = None
                try:
                    runner = await self._manager.create(scenario_id, mode, 1)
                    if reservation is not None:
                        reservation.claim(runner.id)
                        runner.session_protected = True
                    results.append(await runner.run(headless=True))
                except (OSError, ValueError) as error:
                    results.append({"scenario_id": scenario_id, "mode": mode, "error": str(error)})
                finally:
                    if runner is not None:
                        if runner.summary is None:
                            self._manager.errors[runner.id] = "Evaluation interrupted"
                        if finish is not None:
                            finish(runner.id)
                    if reservation is not None:
                        reservation.release()
                    self._manager.prune()
        return {
            "metrics": {
                mode: metrics_for([record for record in results if record["mode"] == mode])
                for mode in modes
            },
            "results": results,
        }
