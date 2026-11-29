from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from backend.app import ROOT
from backend.decision.fallback import FallbackPolicy
from backend.decision.schemas import DecisionAttempt, DecisionRequest, Proposal
from backend.decision.service import DecisionService
from backend.decision.validator import Validator
from backend.runner.logger import RunLogger
from backend.runner.manager import RunManager
from backend.runner.scenarios import ScenarioCatalog


def manager(tmp_path: Path) -> RunManager:
    data = ROOT / "data"
    return RunManager(ScenarioCatalog(data / "scenarios/scenarios.yaml"), data, tmp_path)


def test_rules_benchmark_covers_five_scripted_outcomes(tmp_path: Path) -> None:
    """TC-RUN-01: run S1–S5 through the shared validator and adapter."""
    runs = manager(tmp_path)

    async def exercise():
        for scenario in runs.catalog.scenarios.values():
            runner = runs.build(scenario.id, "rules", 1)
            summary = await runner.run(headless=True)
            journal = RunLogger.read(runner.logger.path)
            assert journal[-1]["data"] == summary
            assert summary["correct_decision"]
            assert summary["safe_landing"] == (scenario.expected_decision != "DEFER_TO_FALLBACK")
            active = [row["data"]["plan_id"] for row in journal if row["type"] == "plan_active"]
            if scenario.id.startswith("S4"):
                assert active.index("recovery_B") < active.index("recovery_C")
            if scenario.id.startswith("S2"):
                assert "fallback_loiter" in active
            if scenario.id.startswith("S3"):
                assert not active

    asyncio.run(exercise())


def test_hardcoded_selector_reaches_b_through_validator(tmp_path: Path) -> None:
    """TC-RUN-02: the hardcoded M2 selector still goes through validation."""

    class FixedSelector:
        async def decide(self, request: DecisionRequest) -> DecisionAttempt:
            proposal = Proposal(
                state_version=request.state_version,
                decision="SELECT_PLAN",
                plan_id="recovery_B",
                rationale="Exercise the recovery B integration path.",
                evidence_ids=(),
            )
            return DecisionAttempt(proposal.model_dump_json())

    runs = manager(tmp_path)
    fallback = FallbackPolicy()
    runs = RunManager(
        runs.catalog,
        runs.data_dir,
        runs.runs_dir,
        lambda _: DecisionService(FixedSelector(), Validator(), fallback),
    )
    scenario_id = next(iter(runs.catalog.scenarios))
    runner = runs.build(scenario_id, "llm", 1)
    summary = asyncio.run(runner.run(headless=True))
    assert summary["landed_site"] == "site_B"
    messages = runner.logger.messages
    assert any(m["type"] == "validation" and not m["data"]["accepted"] for m in messages)
    assert any(m["type"] == "plan_active" and m["data"]["source"] == "llm" for m in messages)


def test_live_ticks_during_pending_model(tmp_path: Path) -> None:
    """TC-RUN-03: a waiting model cannot stall live telemetry."""

    class WaitingSelector:
        async def decide(self, _: DecisionRequest) -> DecisionAttempt:
            await asyncio.sleep(10)
            pytest.fail("Run should cancel the pending decision")

    async def exercise() -> None:
        base = manager(tmp_path)
        runs = RunManager(
            base.catalog,
            base.data_dir,
            base.runs_dir,
            lambda _: DecisionService(WaitingSelector(), Validator(), FallbackPolicy()),
        )
        runner = runs.build(next(iter(runs.catalog.scenarios)), "llm", 32)
        task = asyncio.create_task(runner.run())
        runner.inject(runner.scenario.events[1])
        async with asyncio.timeout(2):
            async for message in runner.logger.stream():
                if message["type"] == "state" and message["t"] >= 0.3:
                    break
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(exercise())
