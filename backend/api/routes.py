from __future__ import annotations

import asyncio
import csv
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from backend.api.traffic import AdsbTraffic
from backend.eval.evaluator import EvalReport, Evaluator
from backend.runner.initialization import (
    ForkAssumptions,
    GenericSimulationProfile,
    ObservedTrackSnapshot,
    ScenarioInitializer,
)
from backend.runner.logger import RunLogger
from backend.runner.manager import RunManager
from backend.runner.scenarios import Event

Mode = Literal["rules", "llm", "llm_lora"]


class StartRun(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    scenario_id: str
    mode: Mode = "rules"
    speed: float = Field(default=1, ge=0.25, le=32)


class ForkRun(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    snapshot_id: str = Field(min_length=1, max_length=128)
    aircraft_id: str = Field(min_length=1, max_length=16, pattern=r"^[a-fA-F0-9~]+$")
    mode: Mode = "rules"
    speed: Literal[1] = 1
    assumptions: ForkAssumptions


class Control(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["pause", "resume", "inject", "stop"]
    event: Event | None = None


class EvalRequest(BaseModel):
    modes: list[Mode] = Field(default_factory=lambda: ["rules", "llm"], min_length=1, max_length=3)
    scenario_ids: list[str] | None = Field(default=None, min_length=1, max_length=20)


def read_cases(path: Path, category: str | None, limit: int) -> list[dict]:
    if not path.is_file():
        return []
    with path.open(encoding="utf-8", newline="") as source:
        cases = []
        for row in csv.DictReader(source):
            if category and row["category"] != category:
                continue
            cases.append(row)
            if len(cases) == limit:
                break
        return cases


def build_router(manager: RunManager, traffic: AdsbTraffic | None = None) -> APIRouter:
    router = APIRouter(prefix="/api")
    evaluator = Evaluator(manager)

    def require_supported(scenario_id: str, mode: str) -> None:
        if scenario_id not in manager.catalog.scenarios:
            raise HTTPException(404, "Unknown scenario")
        if mode not in manager.modes:
            raise HTTPException(422, f"Mode {mode} requires a configured Ollama adapter model")

    def journal_path(run_id: str) -> Path:
        if len(run_id) != 32 or any(character not in "0123456789abcdef" for character in run_id):
            raise HTTPException(404, "Unknown run")
        path = manager.runs_dir / f"{run_id}.jsonl"
        if not path.is_file():
            raise HTTPException(404, "Unknown run")
        return path

    @router.get("/scenarios")
    async def scenarios() -> dict:
        return {**manager.catalog.describe(), "available_modes": manager.modes}

    @router.post("/runs", status_code=201)
    async def start_run(request: StartRun) -> dict:
        require_supported(request.scenario_id, request.mode)
        try:
            runner = await manager.create(request.scenario_id, request.mode, request.speed)
        except (ValueError, OSError) as error:
            raise HTTPException(503, f"Decision service unavailable: {error}") from error
        manager.start(runner)
        return {"run_id": runner.id, **({"model_version": runner.model} if runner.model else {})}

    @router.post("/scenario-forks", status_code=201)
    async def start_fork(request: ForkRun) -> dict:
        if traffic is None:
            raise HTTPException(503, "Observation service unavailable")
        if request.mode not in manager.modes:
            raise HTTPException(422, "Requested model is not configured")
        site = manager.catalog.sites.get(request.assumptions.destination_site)
        if site is None:
            raise HTTPException(422, "Unknown simulated destination")
        try:
            observation = await traffic.observation(
                request.snapshot_id, request.aircraft_id.lower()
            )
            if observation.altitude_reference != "barometric":
                raise ValueError("Observed barometric altitude reference is required")
            snapshot = ObservedTrackSnapshot.model_validate(
                {
                    **observation.model_dump(include=set(ObservedTrackSnapshot.model_fields)),
                    "altitude_datum": "barometric",
                }
            )
            initialization = ScenarioInitializer(GenericSimulationProfile()).initialize(
                snapshot, request.assumptions, destination=site.position
            )
        except ValueError as error:
            raise HTTPException(409, str(error)) from error
        try:
            runner = await manager.create_fork(initialization, request.mode, request.speed)
        except (ValueError, OSError) as error:
            raise HTTPException(503, f"Decision service unavailable: {error}") from error
        # Model/retrieval construction can await slow I/O; freshness must still hold now.
        try:
            await traffic.observation(request.snapshot_id, request.aircraft_id.lower())
        except ValueError as error:
            manager.runs.pop(runner.id, None)
            raise HTTPException(409, str(error)) from error
        manager.start(runner)
        return {
            "run_id": runner.id,
            **({"model_version": runner.model} if runner.model else {}),
            "initialization": initialization.model_dump(mode="json"),
        }

    @router.get("/runs/{run_id}")
    async def get_run(run_id: str) -> dict:
        runner = manager.runs.get(run_id)
        if runner:
            if run_id in manager.errors:
                return {"run_id": run_id, "outcome": "error", "reason": manager.errors[run_id]}
            return (
                dict(runner.summary) if runner.summary else {"run_id": run_id, "outcome": "running"}
            )
        messages = await asyncio.to_thread(RunLogger.read, journal_path(run_id))
        if messages and messages[-1]["type"] == "run_end":
            return messages[-1]["data"]
        return {"run_id": run_id, "outcome": "interrupted"}

    @router.post("/runs/{run_id}/control")
    async def control(run_id: str, request: Control) -> dict:
        runner = manager.runs.get(run_id)
        if runner is None:
            raise HTTPException(404, "Unknown run")
        if runner.summary or runner.stopping or run_id not in manager.tasks:
            raise HTTPException(409, "Run has ended")
        if (request.action == "inject") != (request.event is not None):
            raise HTTPException(422, "An event is required for inject only")
        if request.action == "stop":
            runner.stop()
        elif request.action == "resume":
            runner.resume()
        elif request.action == "pause":
            runner.pause()
        elif request.event is not None:
            try:
                runner.inject(request.event)
            except ValueError as error:
                raise HTTPException(422, str(error)) from error
        return {"run_id": run_id, "action": request.action}

    @router.get("/runs/{run_id}/replay")
    async def replay(run_id: str) -> dict:
        runner = manager.runs.get(run_id)
        if runner:
            return {"messages": runner.logger.messages.copy()}
        return {"messages": await asyncio.to_thread(RunLogger.read, journal_path(run_id))}

    @router.post("/eval")
    async def evaluate(request: EvalRequest) -> EvalReport:
        ids = list(dict.fromkeys(request.scenario_ids or manager.catalog.scenarios))
        modes = list(dict.fromkeys(request.modes))
        for mode in modes:
            for scenario_id in ids:
                require_supported(scenario_id, mode)
        return await evaluator.evaluate(modes, ids)

    @router.get("/cases")
    async def cases(category: str | None = None, limit: int = Query(12, ge=1, le=100)) -> dict:
        path = manager.data_dir / "processed" / "ntsb_emergency_cases.csv"
        return {"cases": await asyncio.to_thread(read_cases, path, category, limit)}

    return router
