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
                rationale="Recovery requested.",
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
    explanations = [m["data"]["rationale"] for m in messages if m["type"] == "proposal"]
    assert any(text.startswith("site_B is confirmed ready.") for text in explanations)
    assert all(text != "Recovery requested." for text in explanations)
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


@pytest.mark.parametrize(
    ("atc_lost", "confirmed_alternate", "destination_closed", "pilot_plan"),
    [
        (False, True, False, "normal_route"),
        (True, True, False, "normal_route"),
        (False, False, False, "normal_route"),
        (True, True, True, "pilot_hold"),
    ],
)
def test_checkin_ends_recovery_or_hold(
    tmp_path: Path,
    atc_lost: bool,
    confirmed_alternate: bool,
    destination_closed: bool,
    pilot_plan: str,
) -> None:
    """TC-RUN-04: check-in restores pilot control after a diversion or simulated hold."""
    from dataclasses import replace

    from backend.runner.scenarios import Event

    runs = manager(tmp_path)
    original = next(iter(runs.catalog.scenarios.values()))
    events = [Event(type="pilot_unresponsive")]
    if atc_lost:
        events.append(Event(type="atc_comm_lost"))
    if confirmed_alternate:
        events.append(Event(type="site_ready", site="site_B"))
    if destination_closed:
        events.append(Event(type="site_closed", site="site_A"))
    events.append(Event(t=5, type="pilot_checkin_ok"))
    runs.catalog.scenarios[original.id] = replace(original, events=tuple(events))
    runner = runs.build(original.id, "rules", 1)

    result = asyncio.run(runner.run(headless=True))

    active = [m["data"] for m in runner.logger.messages if m["type"] == "plan_active"]
    assert active[-2]["plan_id"] == ("recovery_B" if confirmed_alternate else "fallback_loiter")
    assert active[-1]["plan_id"] == pilot_plan and active[-1]["source"] == "pilot"
    assert result["landed_site"] == ("site_A" if pilot_plan == "normal_route" else None)
    assert result["metrics"]["unnecessary_takeovers"] == 0


def test_headless_ticks_then_rejects_without_executing_bad_proposal(tmp_path: Path) -> None:
    """TC-RUN-05: evaluation ticks while an unsafe proposal is pending."""

    class SlowSelector:
        async def decide(self, request: DecisionRequest) -> DecisionAttempt:
            await asyncio.sleep(0.08)
            proposal = Proposal(
                state_version=request.state_version,
                decision="SELECT_PLAN",
                plan_id="invented-plan",
                rationale="Recovery requested.",
                evidence_ids=("invented-evidence",),
            )
            return DecisionAttempt(proposal.model_dump_json())

    runs = manager(tmp_path)
    runs = RunManager(
        runs.catalog,
        runs.data_dir,
        runs.runs_dir,
        lambda _: DecisionService(SlowSelector(), Validator(), FallbackPolicy()),
    )
    runner = runs.build(
        next(key for key in runs.catalog.scenarios if key.startswith("S3")), "llm", 1
    )
    result = asyncio.run(runner.run(headless=True))
    requests = {
        m["data"]["state_version"]: m["t"]
        for m in runner.logger.messages
        if m["type"] == "decision_request"
    }
    checked = [m for m in runner.logger.messages if m["type"] == "validation"]
    assert checked
    assert all(m["t"] > requests[m["data"]["state_version"]] for m in checked)
    assert not any(m["type"] == "proposal" for m in runner.logger.messages)
    assert not any(m["type"] == "plan_active" for m in runner.logger.messages)
    assert result["decision"] == "CONTINUE_LOST_COMMS_POLICY"
    assert result["metrics"]["unnecessary_takeovers"] == 0
    assert result["metrics"]["validator_rejections"] > 0


def test_battery_drop_suspends_recovery_on_last_tick_before_touchdown(tmp_path: Path) -> None:
    """TC-RUN-06: a reserve-invalidating update suspends a current approach immediately."""
    from dataclasses import replace

    from backend.runner.scenarios import Event

    runs = manager(tmp_path)
    original = next(iter(runs.catalog.scenarios.values()))
    events = (Event(type="pilot_unresponsive"), Event(type="site_ready", site="site_B"))
    runs.catalog.scenarios[original.id] = replace(original, events=events)
    nominal = asyncio.run(runs.build(original.id, "rules", 1).run(headless=True))
    assert nominal["landed_site"] == "site_B"
    update_at = round(nominal["sim_seconds"] - 0.1, 1)
    drop = Event(t=update_at, type="battery_low", pct=19)
    runs.catalog.scenarios[original.id] = replace(original, events=(*events, drop))

    runner = runs.build(original.id, "rules", 1)
    result = asyncio.run(runner.run(headless=True))

    assert result["outcome"] == "holding"
    assert not result["correct_decision"]
    assert result["landed_site"] is None
    assert any(
        row["type"] == "validation"
        and row["t"] == update_at
        and row["data"]["reason"] == "active_plan_reserve_invalid"
        for row in runner.logger.messages
    )
    assert not any(
        row["type"] == "state" and row["data"]["phase"] == "landed"
        for row in runner.logger.messages
    )


def test_nested_model_output_falls_back_and_completes_run(tmp_path: Path) -> None:
    """TC-RUN-07: decoder nesting errors go through fallback and complete S1."""

    class NestedResponse:
        async def decide(self, _: DecisionRequest) -> DecisionAttempt:
            return DecisionAttempt("[" * 1100 + "0" + "]" * 1100)

    base = manager(tmp_path)
    runs = RunManager(
        base.catalog,
        base.data_dir,
        base.runs_dir,
        lambda _: DecisionService(NestedResponse(), Validator(), FallbackPolicy()),
    )
    runner = runs.build(next(iter(runs.catalog.scenarios)), "llm", 1)

    result = asyncio.run(runner.run(headless=True))

    journal = RunLogger.read(runner.logger.path)
    assert journal[-1]["type"] == "run_end"
    assert result["landed_site"] == "site_B" and result["safe_landing"]
    assert any(
        row["type"] == "validation" and row["data"]["reason"] == "invalid_proposal"
        for row in journal
    )
    assert any(
        row["type"] == "plan_active"
        and row["data"]["plan_id"] == "recovery_B"
        and row["data"]["source"] == "fallback"
        for row in journal
    )
