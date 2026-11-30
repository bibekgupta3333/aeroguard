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
    assert result["metrics"]["watchdog_activations"] >= 1
    assert result["metrics"]["fallback_uses"] >= result["metrics"]["watchdog_activations"]
    assert runs.catalog.normal_route[0] != runner.catalog.normal_route[0]
    assert runs.catalog.sites["site_B"].status == "unknown"
    assert runner.initialization.observation.lat == 28.49
    assert runner.logger.messages[0]["data"]["lat"] == 28.49
    assert runner.logger.messages[-1]["data"]["benchmark_applicable"] is False


def test_stop_cannot_be_paused_again(tmp_path: Path) -> None:
    """TC-FORK-RUN-02 Stop remains terminal when a subsequent pause races with wakeup."""
    data = ROOT / "data"
    runs = RunManager(ScenarioCatalog(data / "scenarios/scenarios.yaml"), data, tmp_path)
    prepared = initialization()
    prepared = prepared.model_copy(
        update={
            "assumptions": prepared.assumptions.model_copy(update={"pilot_status": "UNRESPONSIVE"})
        }
    )
    runner = runs.build_fork(prepared, "rules")
    runner.pause()
    runner.stop()
    runner.pause()

    async def exercise():
        return await asyncio.wait_for(runner.run(headless=True), timeout=1)

    assert asyncio.run(exercise())["outcome"] == "stopped"
    assert not any(
        message["type"] in {"decision_request", "plan_active"} for message in runner.logger.messages
    )


def test_expiring_landing_confirmation_interrupts_approach(tmp_path: Path) -> None:
    """TC-FORK-RUN-03 A landing window expiring before arrival never authorizes an approach."""
    from backend.runner.site_status import SiteAvailability

    data = ROOT / "data"
    runs = RunManager(ScenarioCatalog(data / "scenarios/scenarios.yaml"), data, tmp_path)
    runner = runs.build_fork(initialization(), "rules")
    runner.apply_site_records(
        (
            SiteAvailability(
                record_id="temporary_B",
                site_id="site_B",
                status="ready",
                source="operator_confirmed_synthetic_notice",
                provenance="fixture confirmed",
                confirmed=True,
                source_authority=1,
                reported_at=0,
                effective_at=0,
                expires_at=2,
            ),
        )
    )
    runner.inject(Event(type="pilot_unresponsive"))
    result = asyncio.run(runner.run(headless=True))
    assert result["outcome"] == "unresolved"
    assert not result["safe_landing"] and result["landed_site"] is None
    assert not any(
        m["type"] == "plan_active" and m["data"]["plan_id"] == "recovery_B"
        for m in runner.logger.messages
    )
    first_request = next(
        m["data"] for m in runner.logger.messages if m["type"] == "decision_request"
    )
    b = next(plan for plan in first_request["candidate_plans"] if plan["site"] == "site_B")
    assert b["availability_covered"] is False
    assert b["eligibility_reason"] == "Availability expires before arrival"
    assert any(
        m["type"] == "validation" and m["data"]["reason"] == "active_site_not_ready"
        for m in runner.logger.messages
    )
    assert runner.logger.messages[-2]["data"]["site_statuses"]["site_B"] == "unknown"


def test_runner_deadline_cancels_a_stuck_decider(tmp_path: Path) -> None:
    """TC-FORK-RUN-04 Runner watchdog bounds a stuck worker while telemetry keeps advancing."""
    cancelled = []

    class Stuck:
        async def decide(self, _: DecisionRequest) -> DecisionAttempt:
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.append(True)

    data = ROOT / "data"
    runs = RunManager(
        ScenarioCatalog(data / "scenarios/scenarios.yaml"),
        data,
        tmp_path,
        lambda _: DecisionService(Stuck(), Validator(), FallbackPolicy()),
    )
    runner = runs.build_fork(initialization(), "llm")
    runner.inject(Event(type="pilot_unresponsive"))

    async def exercise():
        async def stop_after_deadline():
            async for message in runner.logger.stream():
                if (
                    message["type"] == "validation"
                    and message["data"]["reason"] == "deadline_exceeded"
                ):
                    runner.stop()
                    return

        observer = asyncio.create_task(stop_after_deadline())
        result = await asyncio.wait_for(runner.run(headless=True), timeout=4)
        await observer
        return result

    result = asyncio.run(exercise())
    assert result["outcome"] == "stopped"
    assert result["sim_seconds"] > 1 and result["metrics"]["deadline_misses"] >= 1
    assert cancelled
    assert result["latencies_ms"] and result["latencies_ms"][0] >= 2900
