"""Create isolated runs and own their background tasks."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Callable
from copy import copy
from pathlib import Path
from uuid import uuid4

from backend.decision.service import DecisionService, build_decision_service
from backend.planner import PlanGenerator
from backend.sim.adapter import SimMissionAdapter
from backend.sim.aircraft import Aircraft, AircraftState
from backend.sim.performance import RecoveryAllowances

from .initialization import ScenarioInitialization
from .logger import RunLogger
from .runner import ScenarioRunner
from .scenarios import Scenario, ScenarioCatalog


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
        self.errors: dict[str, str] = {}
        self._finished_callbacks: list[Callable[[str], None]] = []
        self._decision_factory = decision_factory
        self._decisions: dict[str, DecisionService] = {}
        self._model_names = {"rules": None, "llm": "gemma3:1b"}
        if adapter_model := os.environ.get("AEROGUARD_LORA_MODEL"):
            self._model_names["llm_lora"] = adapter_model
        self._ollama_url = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")
        if "://" not in self._ollama_url:
            self._ollama_url = f"http://{self._ollama_url}"

    @property
    def ollama_url(self) -> str:
        return self._ollama_url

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
        origin, *_ = self.catalog.normal_route
        state = AircraftState(
            *origin, 240, self.catalog.cruise_speed_mps, 0, scenario.initial_battery_pct
        )
        return self._build_runner(scenario, self.catalog, state, mode, speed)

    def build_fork(
        self, initialization: ScenarioInitialization, mode: str, speed: float = 1
    ) -> ScenarioRunner:
        """Build an independent mission without changing the shared scenario catalogue."""
        catalog = copy(self.catalog)
        catalog.sites = dict(self.catalog.sites)
        catalog.normal_site = initialization.assumptions.destination_site
        catalog.normal_route = (
            initialization.aircraft_state.position,
            *initialization.initial_route,
        )
        catalog.cruise_speed_mps = initialization.assumptions.speed_mps
        catalog.battery_kwh = initialization.profile.battery_kwh
        catalog.reserve_pct = initialization.profile.reserve_pct
        scenario = Scenario(
            id="live_aircraft_fork",
            title=f"Simulated eVTOL proxy · {initialization.observation.callsign or initialization.observation.id}",
            seed=42,
            events=(),
            expected_decision="",
            expected_plan=None,
            initial_battery_pct=initialization.assumptions.battery_pct,
        )
        return self._build_runner(
            scenario,
            catalog,
            initialization.aircraft_state,
            mode,
            speed,
            initialization=initialization,
        )

    def _build_runner(
        self,
        scenario: Scenario,
        catalog: ScenarioCatalog,
        state: AircraftState,
        mode: str,
        speed: float,
        *,
        initialization: ScenarioInitialization | None = None,
    ) -> ScenarioRunner:
        if mode not in self.modes:
            raise ValueError(f"Unsupported decision mode: {mode}")
        decisions = self._decision_service(mode)
        run_id = uuid4().hex
        aircraft = Aircraft(
            state,
            catalog.normal_route[1:],
            cruise_speed_mps=catalog.cruise_speed_mps,
            battery_kwh=catalog.battery_kwh,
        )
        planner = PlanGenerator(
            cruise_speed_mps=catalog.cruise_speed_mps,
            battery_kwh=catalog.battery_kwh,
            reserve_pct=catalog.reserve_pct,
            allowances=RecoveryAllowances() if initialization else None,
        )
        return ScenarioRunner(
            run_id,
            scenario,
            catalog,
            aircraft,
            planner,
            SimMissionAdapter(aircraft),
            decisions,
            RunLogger(self.runs_dir / f"{run_id}.jsonl"),
            mode=mode,
            model=self._model_names[mode],
            speed=speed,
            initialization=initialization,
        )

    async def create_fork(
        self, initialization: ScenarioInitialization, mode: str, speed: float = 1
    ) -> ScenarioRunner:
        runner = await asyncio.to_thread(self.build_fork, initialization, mode, speed)
        self.runs[runner.id] = runner
        return runner

    async def create(self, scenario_id: str, mode: str, speed: float) -> ScenarioRunner:
        # First use can load the retrieval corpus, which must stay off the live event loop.
        runner = await asyncio.to_thread(self.build, scenario_id, mode, speed)
        self.runs[runner.id] = runner
        return runner

    def add_finished_callback(self, callback: Callable[[str], None]) -> None:
        self._finished_callbacks.append(callback)

    def prune(self) -> None:
        completed = [
            identifier
            for identifier, runner in self.runs.items()
            if identifier not in self.tasks
            and (runner.summary is not None or identifier in self.errors)
        ]
        for identifier in completed[:-32]:
            self.runs.pop(identifier, None)
            self.errors.pop(identifier, None)

    def start(self, runner: ScenarioRunner) -> None:
        task = asyncio.create_task(runner.run())
        self.tasks[runner.id] = task
        task.add_done_callback(lambda finished: self._finished(runner, finished))

    def _finished(self, runner: ScenarioRunner, task: asyncio.Task) -> None:
        self.tasks.pop(runner.id, None)
        if task.cancelled():
            self.errors[runner.id] = "Run interrupted"
        elif (error := task.exception()) is not None:
            self.errors[runner.id] = str(error)
        for callback in self._finished_callbacks:
            callback(runner.id)
        self.prune()

    async def close(self) -> None:
        tasks = tuple(self.tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
