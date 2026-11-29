"""Mission execution boundary for approved plans."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from backend.sim.aircraft import Aircraft
from backend.sim.geometry import Waypoint


@dataclass(frozen=True)
class MissionAck:
    plan_id: str
    accepted: bool
    reason: str | None = None


class MissionPlan(Protocol):
    """The fields the adapter consumes from an approved plan."""

    @property
    def plan_id(self) -> str: ...

    @property
    def route(self) -> tuple[Waypoint, ...]: ...


class MissionAdapter(Protocol):
    def apply_plan(self, plan: MissionPlan) -> MissionAck:
        """Apply an approved plan and acknowledge the outcome."""
        ...

    def loiter(self) -> None:
        """Execute the fallback hold."""
        ...


class SimMissionAdapter:
    """Install missions on an injected kinematic aircraft."""

    def __init__(self, aircraft: Aircraft) -> None:
        self._aircraft = aircraft

    def apply_plan(self, plan: MissionPlan) -> MissionAck:
        try:
            self._aircraft.load_route(plan.route)
        except (TypeError, ValueError) as error:
            return MissionAck(plan.plan_id, accepted=False, reason=str(error))
        return MissionAck(plan.plan_id, accepted=True)

    def loiter(self) -> None:
        self._aircraft.loiter()
