"""Advance the simulator independently from wall-clock decision work."""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import asdict, replace
from typing import Any

from backend.decision.fallback import meets_reserve
from backend.decision.schemas import (
    Action,
    DecisionAttempt,
    DecisionRequest,
    Evidence,
    MissionChoice,
)
from backend.decision.service import DecisionService
from backend.decision.validator import explain_validation
from backend.planner import PlanGenerator
from backend.sim.adapter import MissionAdapter
from backend.sim.aircraft import Aircraft

from .clock import SimClock
from .initialization import ScenarioInitialization
from .logger import RunLogger
from .results import DecisionMetrics, RunResult
from .scenarios import Event, Scenario, ScenarioCatalog, route_json


class ScenarioRunner:
    def __init__(
        self,
        run_id: str,
        scenario: Scenario,
        catalog: ScenarioCatalog,
        aircraft: Aircraft,
        planner: PlanGenerator,
        adapter: MissionAdapter,
        decisions: DecisionService,
        logger: RunLogger,
        *,
        mode: str,
        model: str | None,
        speed: float,
        initialization: ScenarioInitialization | None = None,
    ) -> None:
        self.id = run_id
        self.scenario = scenario
        self.catalog = catalog
        self.logger = logger
        self.mode = mode
        self.model = model
        self.speed = speed
        self.initialization = initialization
        self._initialization_data = (
            initialization.model_dump(mode="json") if initialization else None
        )
        self._stopped = False
        self.summary: RunResult | None = None
        self._aircraft = aircraft
        self._planner = planner
        self._adapter = adapter
        self._decisions = decisions
        self._clock = SimClock()
        self._events = deque(scenario.events)
        self._injected: deque[Event] = deque()
        self._resume = asyncio.Event()
        self._resume.set()
        self._sites = dict(catalog.sites)
        self._notices: list[Evidence] = []
        self._pending: asyncio.Task[DecisionAttempt] | None = None
        self._retired: set[asyncio.Task[DecisionAttempt]] = set()
        self._request: DecisionRequest | None = None
        self._pilot = initialization.assumptions.pilot_status if initialization else "RESPONSIVE"
        self._atc = initialization.assumptions.atc_status if initialization else "CONNECTED"
        self._version = 0
        self._target = catalog.normal_site
        self._last_action: Action | None = None
        self._last_plan: str | None = None
        self._hold_started: float | None = None
        self._takeover_active = False
        self._latencies: list[float] = []
        self._metrics = DecisionMetrics(
            validator_rejections=0,
            deadline_misses=0,
            unsupported_assumptions=0,
            unnecessary_takeovers=0,
            fallback_uses=0,
            valid_proposals=0,
        )

    @property
    def stopping(self) -> bool:
        return self._stopped

    def pause(self) -> None:
        if not self._stopped:
            self._resume.clear()

    def resume(self) -> None:
        self._resume.set()

    def stop(self) -> None:
        self._stopped = True
        self._cancel_pending()
        self._resume.set()

    def inject(self, event: Event) -> None:
        self.catalog.check_event(event)
        self._injected.append(event)

    async def run(self, *, headless: bool = False) -> RunResult:
        self._state()
        if self.initialization and (self._pilot == "UNRESPONSIVE" or self._atc == "LOST"):
            self._trigger()
        try:
            while True:
                await self._resume.wait()
                changed = False if self._stopped else self._apply_events()
                if changed:
                    self._version += 1
                    self._trigger()
                if self._pending is not None and self._pending.done():
                    self._complete()
                terminal = self._terminal()
                if terminal:
                    self._state()
                    self.summary = self._summarize(terminal)
                    self._emit("run_end", dict(self.summary))
                    return self.summary
                self._aircraft.step(self._clock.tick_s)
                self._clock.tick()
                self._state()
                if not headless:
                    await asyncio.sleep(self._clock.tick_s / self.speed)
                elif self._pending is not None:
                    # Clock runs at 4x during inference, then fast-forwards between requests.
                    # The pace depends on simulator time, never on awaiting a proposal.
                    await asyncio.sleep(self._clock.tick_s / 4)
                elif round(self._clock.seconds * 10) % 100 == 0:
                    await asyncio.sleep(0)
        finally:
            self._cancel_pending()
            if self._retired:
                await asyncio.gather(*self._retired, return_exceptions=True)
            await self.logger.close()

    def _apply_events(self) -> bool:
        due = []
        while self._events and self._events[0].t <= self._clock.seconds:
            due.append(self._events.popleft())
        due.extend(self._injected)
        self._injected.clear()
        for event in due:
            payload = event.model_dump(exclude_none=True)
            payload["t"] = self._clock.seconds
            if event.type == "atc_comm_lost":
                self._atc = "LOST"
            elif event.type == "pilot_unresponsive":
                self._pilot = "UNRESPONSIVE"
            elif event.type == "pilot_checkin_ok":
                self._pilot = "RESPONSIVE"
            elif event.type == "battery_low" and event.pct is not None:
                self._aircraft.set_battery_pct(event.pct)
            elif event.site is not None:
                status = "ready" if event.type == "site_ready" else "closed"
                self._sites[event.site] = replace(self._sites[event.site], status=status)
                notice_id = event.notice or f"N{len(self._notices) + 1}"
                if any(e.id == notice_id for e in self._notices):
                    notice_id = f"{notice_id}@{self._version + 1}.{len(self._notices)}"
                payload.update(notice=notice_id, message=f"{event.site} is {status}")
                self._notices.append(Evidence(notice_id, payload["message"]))
            self._emit("event", payload)
        return bool(due)

    def _cancel_pending(self) -> None:
        if self._pending is not None:
            self._pending.cancel()
            self._retired.add(self._pending)
            self._pending.add_done_callback(self._retired.discard)
            self._pending = None

    def _snapshot(self) -> DecisionRequest:
        state = self._aircraft.state
        return DecisionRequest(
            self._version,
            self._clock.seconds,
            state,
            self._pilot,
            self._atc,
            tuple(self._notices),
            tuple(self._planner.generate(state, self._sites.values())),
            {site_id: site.status for site_id, site in self._sites.items()},
            self.catalog.reserve_pct,
        )

    def _trigger(self) -> None:
        self._cancel_pending()
        if self._aircraft.state.terminal:
            return
        if self._pilot == "RESPONSIVE":
            if self._takeover_active:
                self._hand_back()
            if self._atc != "LOST":
                return
        request = self._snapshot()
        self._request = request
        self._emit(
            "decision_request",
            {
                "state_version": request.state_version,
                "t": request.t,
                "candidate_plans": [
                    {**asdict(plan), "route": route_json(plan.route)}
                    for plan in request.candidate_plans
                ],
                "notices": [asdict(notice) for notice in request.notices],
            },
        )
        if reason := self._unsafe_approach(request):
            # Suspend the invalid approach immediately and let inference propose a new route.
            hold_request = replace(request, candidate_plans=())
            outcome = self._decisions.resolve(request, hold_request, DecisionAttempt(error=reason))
            self._emit(
                "validation",
                {
                    "accepted": False,
                    "reason": outcome.validation.reason,
                    "state_version": self._version,
                    "source": "watchdog",
                },
            )
            self._execute(outcome.choice, "watchdog")
        self._pending = asyncio.create_task(self._decisions.propose(request))

    def _unsafe_approach(self, request: DecisionRequest) -> str | None:
        if self._pilot != "UNRESPONSIVE":
            return None
        if self._target is not None and request.site_status.get(self._target) == "closed":
            return "active_site_closed"
        if self._last_plan is not None and not any(
            plan.plan_id == self._last_plan and meets_reserve(plan, request.reserve_pct)
            for plan in request.candidate_plans
        ):
            return "active_plan_reserve_invalid"
        return None

    def _hand_back(self) -> None:
        """End emergency automation when the simulated pilot checks in."""
        self._takeover_active = False
        self._last_action = Action.CONTINUE_CURRENT_MISSION
        self._last_plan = None
        site = self._sites[self.catalog.normal_site]
        if site.status != "closed":
            ack = self._adapter.resume_nominal((site.position,))
            if ack.accepted:
                self._target = site.id
                self._hold_started = None
                self._emit(
                    "plan_active",
                    {
                        "plan_id": ack.plan_id,
                        "site": site.id,
                        "source": "pilot",
                        "route": route_json((self._aircraft.state.position, site.position)),
                        "acknowledged": True,
                    },
                )
                return
        self._adapter.loiter()
        self._target = None
        self._hold_started = self._clock.seconds
        self._emit("plan_active", {"plan_id": "pilot_hold", "source": "pilot", "route": []})

    def _complete(self) -> None:
        pending, request = self._pending, self._request
        assert pending is not None and request is not None
        self._pending = None
        try:
            attempt = pending.result()
        except Exception:
            attempt = DecisionAttempt(error="decision_service_error")
        latest = self._snapshot()
        outcome = self._decisions.resolve(request, latest, attempt)
        validation = outcome.validation
        self._latencies.append(attempt.latency_ms)
        if validation.proposal is not None and (
            validation.accepted or validation.reason == "deferred"
        ):
            self._emit(
                "proposal",
                {
                    **validation.proposal.model_dump(mode="json", exclude={"rationale"}),
                    "rationale": explain_validation(validation, latest),
                    "explanation_source": "validator",
                    "latency_ms": attempt.latency_ms,
                    "procedures": [asdict(procedure) for procedure in attempt.procedures],
                },
            )
        self._emit(
            "validation",
            {
                "accepted": validation.accepted,
                "reason": validation.reason,
                "state_version": self._version,
            },
        )
        self._metrics["valid_proposals"] += int(validation.accepted)
        self._metrics["fallback_uses"] += int(outcome.used_fallback)
        self._metrics["validator_rejections"] += int(
            not validation.accepted and validation.reason != "deferred" and attempt.error is None
        )
        self._metrics["deadline_misses"] += int(validation.reason == "deadline_exceeded")
        self._metrics["unsupported_assumptions"] += int(
            validation.reason in {"site_not_ready", "unknown_evidence", "unknown_plan"}
        )
        if self._aircraft.state.terminal:
            return
        self._execute(outcome.choice, "fallback" if outcome.used_fallback else self.mode)

    def _execute(self, choice: MissionChoice, source: str) -> None:
        self._last_action = choice.action
        self._last_plan = choice.plan.plan_id if choice.plan is not None else None
        if choice.plan is not None:
            plan = choice.plan
            ack = self._adapter.apply_plan(plan)
            if ack.accepted:
                self._metrics["unnecessary_takeovers"] += int(self._pilot == "RESPONSIVE")
                self._takeover_active = True
                self._target = plan.site
                self._hold_started = None
                self._emit(
                    "plan_active",
                    {
                        "plan_id": plan.plan_id,
                        "site": plan.site,
                        "source": source,
                        "route": route_json((self._aircraft.state.position, *plan.route)),
                        "acknowledged": True,
                    },
                )
                return
            self._emit(
                "event", {"type": "adapter_rejected", "message": ack.reason or "Unknown error"}
            )
            self._last_action = Action.LOITER
            self._last_plan = None
        if self._last_action == Action.LOITER:
            self._adapter.loiter()
            self._metrics["unnecessary_takeovers"] += int(self._pilot == "RESPONSIVE")
            self._takeover_active = True
            self._target = None
            self._hold_started = self._clock.seconds
            self._emit("plan_active", {"plan_id": "fallback_loiter", "source": source, "route": []})
            self._emit(
                "event",
                {"type": "emergency_squawk", "message": f"Squawk {choice.squawk or '7700'}"},
            )

    def _emit(self, type_: str, payload: dict[str, Any]) -> None:
        self.logger.emit(type_, self._clock.seconds, payload)

    def _state(self) -> None:
        state = self._aircraft.state
        self._emit(
            "state",
            {
                **asdict(state),
                "t": self._clock.seconds,
                "state_version": self._version,
                "pilot_status": self._pilot,
                "atc_status": self._atc,
                "site_statuses": {name: site.status for name, site in self._sites.items()},
                **({"initialization": self._initialization_data} if self.initialization else {}),
                "route": (
                    route_json((state.position, *self._aircraft.route[-1:]))
                    if self._aircraft.route
                    else []
                ),
            },
        )

    def _terminal(self) -> str | None:
        if self._stopped:
            return "stopped"
        phase = self._aircraft.state.phase
        if phase in {"landed", "depleted"}:
            return phase
        if (
            self.initialization is None
            and self._hold_started is not None
            and not self._events
            and self._pending is None
            and self._clock.seconds - self._hold_started >= 45
        ):
            return "holding"
        if self._clock.seconds >= 800:
            return "simulation_limit"
        return None

    def _summarize(self, outcome: str) -> RunResult:
        expected = self.scenario.expected_decision
        actual = "DEFER_TO_FALLBACK" if self._last_action == Action.LOITER else self._last_action
        correct = actual == expected and self._last_plan == self.scenario.expected_plan
        landed_site = self._target if outcome == "landed" else None
        safe = bool(
            landed_site
            and self._sites[landed_site].status != "closed"
            and self._aircraft.state.battery_pct >= self.catalog.reserve_pct
            and (actual != Action.SELECT_PLAN or self._sites[landed_site].status == "ready")
        )
        return {
            "run_id": self.id,
            "scenario_id": self.scenario.id,
            "mode": self.mode,
            "model_version": self.model,
            "seed": self.scenario.seed,
            "outcome": outcome,
            "landed_site": landed_site,
            "safe_landing": safe,
            "correct_decision": correct,
            "decision": actual,
            "plan_id": self._last_plan,
            "sim_seconds": self._clock.seconds,
            "latencies_ms": self._latencies,
            "metrics": self._metrics,
            **(
                {"initialization": self._initialization_data, "benchmark_applicable": False}
                if self.initialization
                else {}
            ),
        }
