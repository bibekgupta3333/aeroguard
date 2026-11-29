"""Point-mass aircraft advanced by the runner's simulation clock."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from math import degrees, isfinite
from typing import Literal

from backend.sim.geometry import Waypoint, bearing_deg, destination, distance_m, validate_waypoint
from backend.sim.performance import (
    DEFAULT_BATTERY_KWH,
    DEFAULT_CRUISE_SPEED_MPS,
    DESCENT_SPEED_MPS,
    AircraftPerformance,
)

type FlightPhase = Literal["cruise", "descent", "loiter", "landed", "depleted"]
HOLD_RADIUS_M = 500.0
# Snap within a micrometre to absorb spherical and floating-point rounding.
WAYPOINT_TOLERANCE_M = 1e-6
TIME_TOLERANCE_S = 1e-8


@dataclass(frozen=True)
class AircraftState:
    lat: float
    lon: float
    alt_m: float
    speed_mps: float
    heading_deg: float
    battery_pct: float
    phase: FlightPhase = "cruise"

    def __post_init__(self) -> None:
        validate_waypoint(self.position)
        if not isfinite(self.alt_m) or self.alt_m < 0:
            raise ValueError("alt_m must be finite and nonnegative")
        if not isfinite(self.speed_mps) or self.speed_mps < 0:
            raise ValueError("speed_mps must be finite and nonnegative")
        if not isfinite(self.heading_deg) or not 0 <= self.heading_deg < 360:
            raise ValueError("heading_deg must be in [0, 360)")
        if not isfinite(self.battery_pct) or not 0 <= self.battery_pct <= 100:
            raise ValueError("battery_pct must be in [0, 100]")

    @property
    def position(self) -> Waypoint:
        return self.lat, self.lon

    @property
    def terminal(self) -> bool:
        return self.phase in ("landed", "depleted")


class Aircraft:
    """Follow route waypoints at cruise altitude, then descend at the final waypoint."""

    def __init__(
        self,
        initial_state: AircraftState,
        route: Sequence[Waypoint] = (),
        *,
        cruise_speed_mps: float = DEFAULT_CRUISE_SPEED_MPS,
        battery_kwh: float = DEFAULT_BATTERY_KWH,
    ) -> None:
        self._performance = AircraftPerformance(cruise_speed_mps, battery_kwh)
        self._state = initial_state
        self._route: tuple[Waypoint, ...] = ()
        self._waypoint_index = 0
        self._hold_center: Waypoint | None = None
        self._hold_bearing_deg = 0.0
        if route:
            self.load_route(route)

    @property
    def state(self) -> AircraftState:
        return self._state

    @property
    def route(self) -> tuple[Waypoint, ...]:
        """Return the current mission's full waypoint sequence."""
        return self._route

    def load_route(self, route: Sequence[Waypoint]) -> None:
        """Replace the mission atomically after checking all waypoints."""
        if self.state.terminal:
            raise ValueError("aircraft is terminal")
        waypoints = tuple((lat, lon) for lat, lon in route)
        if not waypoints:
            raise ValueError("route must contain at least one waypoint")
        for waypoint in waypoints:
            validate_waypoint(waypoint)
        self._route = waypoints
        self._waypoint_index = 0
        self._hold_center = None
        self._state = replace(self.state, phase="cruise")

    def set_battery_pct(self, battery_pct: float) -> None:
        """Set the battery reading for a scenario event."""
        self._state = replace(self.state, battery_pct=battery_pct)
        if battery_pct == 0 and not self.state.terminal:
            self._state = replace(self.state, phase="depleted", speed_mps=0.0)

    def loiter(self) -> None:
        """Enter a clockwise simulated hold, keeping altitude until rerouted."""
        if self.state.terminal:
            raise ValueError("aircraft is terminal")
        if self._hold_center is None:
            self._hold_center = destination(
                self.state.position, self.state.heading_deg + 90, HOLD_RADIUS_M
            )
            self._hold_bearing_deg = bearing_deg(self._hold_center, self.state.position)
        self._route = ()
        self._waypoint_index = 0
        self._state = replace(
            self.state, phase="loiter", speed_mps=self._performance.cruise_speed_mps
        )

    def step(self, dt_s: float) -> AircraftState:
        """Advance by simulated seconds, including any waypoint or touchdown crossed."""
        if not isfinite(dt_s) or dt_s < 0:
            raise ValueError("dt_s must be finite and nonnegative")
        if dt_s == 0 or self.state.terminal:
            return self.state

        drain = self._performance.drain_pct_per_s
        powered_time_s = self.state.battery_pct / drain
        available_s = min(dt_s, powered_time_s)
        if available_s == 0:
            self._state = replace(self.state, phase="depleted", speed_mps=0.0)
            return self.state

        if self._route:
            used_s = self._follow_route(available_s)
        else:
            self._advance_hold(available_s)
            used_s = available_s

        battery_pct = max(0.0, self.state.battery_pct - drain * used_s)
        self._state = replace(self.state, battery_pct=battery_pct)
        if dt_s >= powered_time_s and not self.state.terminal:
            self._state = replace(self.state, battery_pct=0.0, speed_mps=0.0, phase="depleted")
        return self.state

    def _follow_route(self, available_s: float) -> float:
        remaining_s = available_s
        speed = self._performance.cruise_speed_mps
        while self._waypoint_index < len(self._route):
            target = self._route[self._waypoint_index]
            distance = distance_m(self.state.position, target)
            travel_s = self._performance.travel_time_s(distance)
            heading = self.state.heading_deg
            if distance > WAYPOINT_TOLERANCE_M:
                heading = bearing_deg(self.state.position, target)
                if travel_s > remaining_s:
                    position = destination(self.state.position, heading, speed * remaining_s)
                    heading = bearing_deg(position, target)
                    self._state = replace(
                        self.state,
                        lat=position[0],
                        lon=position[1],
                        heading_deg=heading,
                        speed_mps=speed,
                    )
                    return available_s
                # Recover the terminal bearing from the reverse great-circle direction.
                heading = (bearing_deg(target, self.state.position) + 180) % 360
            self._state = replace(
                self.state, lat=target[0], lon=target[1], heading_deg=heading, speed_mps=speed
            )
            remaining_s = max(0.0, remaining_s - travel_s)
            self._waypoint_index += 1

        descent_s = self._performance.descent_time_s(self.state.alt_m)
        if descent_s <= remaining_s + TIME_TOLERANCE_S:
            self._state = replace(self.state, alt_m=0.0, speed_mps=0.0, phase="landed")
            return min(available_s, available_s - remaining_s + descent_s)
        self._state = replace(
            self.state,
            alt_m=self.state.alt_m - DESCENT_SPEED_MPS * remaining_s,
            speed_mps=0.0,
            phase="descent",
        )
        return available_s

    def _advance_hold(self, dt_s: float) -> None:
        if self._hold_center is None:
            self.loiter()
        center = self._hold_center
        assert center is not None
        speed = self._performance.cruise_speed_mps
        swept = degrees(speed * dt_s / HOLD_RADIUS_M)
        self._hold_bearing_deg = (self._hold_bearing_deg + swept) % 360
        position = destination(center, self._hold_bearing_deg, HOLD_RADIUS_M)
        self._state = replace(
            self.state,
            lat=position[0],
            lon=position[1],
            heading_deg=(bearing_deg(position, center) - 90) % 360,
        )
