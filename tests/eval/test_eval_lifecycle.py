from __future__ import annotations

import asyncio
from pathlib import Path
from uuid import uuid4

import pytest

from backend.app import ROOT
from backend.eval.evaluator import Evaluator
from backend.runner.manager import RunManager
from backend.runner.scenarios import ScenarioCatalog


class CancelledRun:
    def __init__(self) -> None:
        self.id = uuid4().hex
        self.summary = None

    async def run(self, *, headless: bool) -> None:
        raise asyncio.CancelledError


def test_cancelled_evaluations_are_prunable(tmp_path: Path) -> None:
    """TC-EVAL-LIFECYCLE-01 Cancelled evaluations retain at most the completed-run memory limit."""
    data = ROOT / "data"
    manager = RunManager(ScenarioCatalog(data / "scenarios/scenarios.yaml"), data, tmp_path)

    async def create(*_) -> CancelledRun:
        run = CancelledRun()
        manager.runs[run.id] = run
        return run

    manager.create = create

    async def exercise() -> None:
        evaluator = Evaluator(manager)
        for _ in range(35):
            with pytest.raises(asyncio.CancelledError):
                await evaluator.evaluate(["rules"], [next(iter(manager.catalog.scenarios))])
        assert len(manager.runs) == 32
        assert len(manager.errors) == 32
        assert set(manager.runs) == set(manager.errors)

    asyncio.run(exercise())
