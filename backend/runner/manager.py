"""Create isolated runs and own their background tasks."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Callable
from pathlib import Path
from uuid import uuid4

from backend.decision.service import DecisionService, build_decision_service
from backend.planner import PlanGenerator
from backend.sim.adapter import SimMissionAdapter
from backend.sim.aircraft import Aircraft, AircraftState

from .logger import RunLogger
from .runner import ScenarioRunner
from .scenarios import ScenarioCatalog


class RunManager:
    def __init__(
        self,
        catalog: ScenarioCatalog,
        data_dir: Path,
        runs_dir: Path,
        decision_factory: Callable[[str], DecisionService] | None = None,
    ) -> None:
        self.catalog = catalog
        self.data_dir = data_dir
        self.runs_dir = runs_dir
        self.runs: dict[str, ScenarioRunner] = {}
        self.tasks: dict[str, asyncio.Task] = {}
        self._decision_factory = decision_factory
        self._decisions: dict[str, DecisionService] = {}
        self._model_names = {"rules": None, "llm": "gemma3:1b"}
        if adapter_model := os.environ.get("AEROGUARD_LORA_MODEL"):
            self._model_names["llm_lora"] = adapter_model
        self._ollama_url = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")
        if "://" not in self._ollama_url:
            self._ollama_url = f"http://{self._ollama_url}"

    @property
    def modes(self) -> list[str]:
        return list(self._model_names)

    def _decision_service(self, mode: str) -> DecisionService:
        if mode not in self._decisions:
            self._decisions[mode] = (
                self._decision_factory(mode)
                if self._decision_factory
                else build_decision_service(
                    "rules" if mode == "rules" else "llm",
                    model=self._model_names[mode] or "gemma3:1b",
                    base_url=self._ollama_url,
                    data_dir=self.data_dir,
                )
            )
        return self._decisions[mode]

    def build(self, scenario_id: str, mode: str, speed: float) -> ScenarioRunner:
        scenario = self.catalog.scenarios[scenario_id]
        decisions = self._decision_service(mode)
        run_id = uuid4().hex
        catalog = self.catalog
        origin, *waypoints = catalog.normal_route
        aircraft = Aircraft(
            AircraftState(*origin, 240, catalog.cruise_speed_mps, 0, scenario.initial_battery_pct),
            waypoints,
            cruise_speed_mps=catalog.cruise_speed_mps,
            battery_kwh=catalog.battery_kwh,
        )
        planner = PlanGenerator(
            cruise_speed_mps=catalog.cruise_speed_mps,
            battery_kwh=catalog.battery_kwh,
            reserve_pct=catalog.reserve_pct,
        )
        return ScenarioRunner(
            run_id,
            scenario,
            self.catalog,
            aircraft,
            planner,
            SimMissionAdapter(aircraft),
            decisions,
            RunLogger(self.runs_dir / f"{run_id}.jsonl"),
            mode=mode,
            model=self._model_names[mode],
            speed=speed,
        )

    async def create(self, scenario_id: str, mode: str, speed: float) -> ScenarioRunner:
        # First use can load the retrieval corpus, which must stay off the live event loop.
        runner = await asyncio.to_thread(self.build, scenario_id, mode, speed)
        self.runs[runner.id] = runner
        return runner

    def start(self, runner: ScenarioRunner) -> None:
        task = asyncio.create_task(runner.run())
        self.tasks[runner.id] = task
        task.add_done_callback(lambda finished: self._finished(runner, finished))

    def _finished(self, runner: ScenarioRunner, task: asyncio.Task) -> None:
        self.tasks.pop(runner.id, None)
        if (
            not task.cancelled()
            and (error := task.exception()) is not None
            and runner.summary is None
        ):
            runner.summary = {"run_id": runner.id, "outcome": "error", "reason": str(error)}

    async def close(self) -> None:
        tasks = tuple(self.tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
