"""Estimate direct recovery missions from an immutable aircraft snapshot."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from math import isfinite
from typing import Literal

from backend.sim.aircraft import AircraftState
from backend.sim.geometry import Waypoint, distance_m, validate_waypoint
from backend.sim.performance import (
    DEFAULT_BATTERY_KWH,
    DEFAULT_CRUISE_SPEED_MPS,
    AircraftPerformance,
    RecoveryAllowances,
)

type SiteStatus = Literal["unknown", "ready", "closed"]


@dataclass(frozen=True)
class Site:
    id: str
    lat: float
    lon: float
    status: SiteStatus = "unknown"

    def __post_init__(self) -> None:
        if not self.id.startswith("site_") or self.id == "site_":
            raise ValueError("site id must have the form site_<suffix>")
        validate_waypoint(self.position)

    @property
    def position(self) -> Waypoint:
        return self.lat, self.lon


@dataclass(frozen=True)
class CandidatePlan:
    plan_id: str
    site: str
    route: tuple[Waypoint, ...]
    eta_s: float
    energy_end_pct: float
    reachable: bool
    direct_airtime_s: float = 0.0
    planning_margin_s: float = 0.0
    planning_margin_pct: float = 0.0
    recovery_allowances: RecoveryAllowances | None = None
    availability_valid_until_s: float | None = None
    availability_covered: bool = True
    eligibility_reason: str | None = None


class PlanGenerator:
    """Estimate time and battery through touchdown for each supplied site."""

    def __init__(
        self,
        *,
        cruise_speed_mps: float = DEFAULT_CRUISE_SPEED_MPS,
        battery_kwh: float = DEFAULT_BATTERY_KWH,
        reserve_pct: float = 20.0,
        allowances: RecoveryAllowances | None = None,
    ) -> None:
        self._performance = AircraftPerformance(cruise_speed_mps, battery_kwh, allowances)
        if not isfinite(reserve_pct) or not 0 <= reserve_pct <= 100:
            raise ValueError("reserve_pct must be in [0, 100]")
        self._reserve_pct = reserve_pct

    def generate(self, state: AircraftState, sites: Iterable[Site]) -> list[CandidatePlan]:
        """Return one candidate per site in input order, regardless of readiness."""
        return [self._candidate(state, site) for site in sites]

    def _candidate(self, state: AircraftState, site: Site) -> CandidatePlan:
        performance = self._performance
        cruise_s = performance.travel_time_s(distance_m(state.position, site.position))
        direct_airtime_s = cruise_s + performance.descent_time_s(state.alt_m)
        eta_s = direct_airtime_s + performance.planning_margin_s
        energy_end_pct = state.battery_pct - eta_s * performance.drain_pct_per_s
        # The route holds only future waypoints, so application never revisits the snapshot.
        return CandidatePlan(
            plan_id=f"recovery_{site.id.removeprefix('site_')}",
            site=site.id,
            route=(site.position,),
            eta_s=eta_s,
            energy_end_pct=max(0.0, energy_end_pct),
            reachable=(
                not state.terminal and state.battery_pct > 0 and energy_end_pct >= self._reserve_pct
            ),
            direct_airtime_s=direct_airtime_s,
            planning_margin_s=performance.planning_margin_s,
            planning_margin_pct=performance.planning_margin_pct,
            recovery_allowances=performance.allowances,
        )
