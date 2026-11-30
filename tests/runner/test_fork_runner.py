from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path

import pytest

from backend.app import ROOT
from backend.decision.fallback import FallbackPolicy
from backend.decision.schemas import DecisionAttempt, DecisionRequest, Proposal
from backend.decision.service import DecisionService
from backend.decision.validator import Validator
from backend.runner.initialization import (
    ForkAssumptions,
    GenericSimulationProfile,
    ObservedTrackSnapshot,
    ScenarioInitializer,
)
from backend.runner.manager import RunManager
from backend.runner.scenarios import Event, ScenarioCatalog


def initialization():
    now = datetime.now(UTC)
    return ScenarioInitializer(GenericSimulationProfile()).initialize(
        ObservedTrackSnapshot(
            snapshot_id="fixture",
            id="abc123",
            lat=28.49,
            lon=-81.35,
            track=25,
            alt=1000,
            gspeed=95,
            observed_at=now,
            received_at=now,
            age_s=0,
            on_ground=False,
        ),
        ForkAssumptions(proxy_accepted=True, battery_pct=85),
        destination=(28.5383, -81.3792),
    )


@pytest.mark.e2e
def test_fork_replans_after_runtime_site_closure(tmp_path: Path) -> None:
    """TC-FORK-RUN-01 Mock model choices pass validation and execute a midflight diversion."""

    class FixtureModel:
        async def decide(self, request: DecisionRequest) -> DecisionAttempt:
            available = [
                plan
                for plan in request.candidate_plans
                if request.site_status[plan.site] == "ready" and plan.reachable
            ]
            plan = min(available, key=lambda plan: plan.eta_s) if available else None
            proposal = Proposal(
                decision="SELECT_PLAN" if plan else "DEFER_TO_FALLBACK",
                plan_id=plan.plan_id if plan else None,
                state_version=request.state_version,
                evidence_ids=tuple(e.id for e in request.notices),
                rationale="Recovery requested." if plan else "Fallback requested.",
            )
            return DecisionAttempt(proposal.model_dump_json())

    data = ROOT / "data"
    catalog = ScenarioCatalog(data / "scenarios/scenarios.yaml")
    runs = RunManager(
        catalog,
        data,
        tmp_path,
        lambda _: DecisionService(FixtureModel(), Validator(), FallbackPolicy()),
    )
    runner = runs.build_fork(initialization(), "llm")
    runner.inject(Event(type="pilot_unresponsive"))
    runner.inject(Event(type="site_closed", site="site_A"))
    runner.inject(Event(type="site_ready", site="site_B"))

    async def exercise():
        async def close_after_execution():
            async for message in runner.logger.stream():
                if message["type"] == "plan_active" and message["data"]["plan_id"] == "recovery_B":
                    runner.inject(Event(type="site_closed", site="site_B"))
                    runner.inject(Event(type="site_ready", site="site_C"))
                    return

        observer = asyncio.create_task(close_after_execution())
        result = await runner.run(headless=True)
        await observer
        return result

    result = asyncio.run(exercise())
    active = [m["data"]["plan_id"] for m in runner.logger.messages if m["type"] == "plan_active"]
    assert active.index("recovery_B") < active.index("recovery_C")
    assert result["landed_site"] == "site_C" and result["safe_landing"]
    assert result["metrics"]["valid_proposals"] >= 2
    assert runs.catalog.normal_route[0] != runner.catalog.normal_route[0]
    assert runs.catalog.sites["site_B"].status == "unknown"
    assert runner.initialization.observation.lat == 28.49
    assert runner.logger.messages[0]["data"]["lat"] == 28.49
    assert runner.logger.messages[-1]["data"]["benchmark_applicable"] is False


def test_stop_cannot_be_paused_again(tmp_path: Path) -> None:
    """TC-FORK-RUN-02 Stop remains terminal when a subsequent pause races with wakeup."""
    data = ROOT / "data"
    runs = RunManager(ScenarioCatalog(data / "scenarios/scenarios.yaml"), data, tmp_path)
    runner = runs.build_fork(initialization(), "rules")
    runner.pause()
    runner.stop()
    runner.pause()

    async def exercise():
        return await asyncio.wait_for(runner.run(headless=True), timeout=1)

    assert asyncio.run(exercise())["outcome"] == "stopped"
