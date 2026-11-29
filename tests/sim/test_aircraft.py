from __future__ import annotations

import math
from dataclasses import FrozenInstanceError

import pytest

from backend.sim.aircraft import Aircraft, AircraftState
from backend.sim.geometry import EARTH_RADIUS_M, Waypoint, bearing_deg, destination, distance_m


def test_aircraft_cruises_at_configured_speed() -> None:
    """TC-SIM-01: Cruise 600 m in ten simulated seconds at 60 m/s."""
    initial = AircraftState(0, 0, 450, 60, 90, 70)
    aircraft = Aircraft(initial, [(0, 1)])

    for _ in range(100):
        state = aircraft.step(0.1)

    assert distance_m(initial.position, state.position) == pytest.approx(600, rel=0.01)
    assert state.alt_m == 450
    assert state.speed_mps == 60
    assert state.heading_deg == pytest.approx(90)
    assert state.phase == "cruise"
    with pytest.raises(FrozenInstanceError):
        initial.battery_pct = 0


def test_battery_exhaustion_stops_movement() -> None:
    """TC-SIM-02: Battery drains only while powered and never goes negative."""
    aircraft = Aircraft(AircraftState(0, 0, 450, 60, 90, 0.1), [(0, 1)])
    first = aircraft.step(1)
    depleted = aircraft.step(100)

    assert 0 < first.battery_pct < 0.1
    assert depleted.battery_pct == 0
    assert depleted.phase == "depleted"
    assert depleted.speed_mps == 0
    assert distance_m((0, 0), depleted.position) == pytest.approx(151.2)
    assert aircraft.step(10) == depleted


def test_same_inputs_produce_identical_trajectory() -> None:
    """TC-SIM-04: Replaying the same simulation inputs yields identical snapshots."""
    initial = AircraftState(28.49, -81.35, 450, 60, 0, 60)
    ticks = [0.1] * 30

    def replay() -> list[AircraftState]:
        aircraft = Aircraft(initial, [(28.5383, -81.3792)])
        first_leg = [aircraft.step(dt_s) for dt_s in ticks]
        aircraft.loiter()
        holding = [aircraft.step(dt_s) for dt_s in ticks]
        aircraft.load_route([(28.4312, -81.3081)])
        return first_leg + holding + [aircraft.step(dt_s) for dt_s in ticks]

    assert replay() == replay()


def test_step_crosses_waypoints_and_stops_draining_at_touchdown() -> None:
    """TC-SIM-05: A single tick traverses waypoints and uses only airborne energy."""
    first = destination((0, 0), 90, 600)
    pad = destination(first, 0, 600)
    aircraft = Aircraft(AircraftState(0, 0, 60, 60, 90, 70), [(0, 0), first, pad])

    landed = aircraft.step(100)

    assert landed.position == pad
    assert landed.alt_m == landed.speed_mps == 0
    assert landed.phase == "landed"
    assert landed.battery_pct == pytest.approx(70 - 30 * 200 * 100 / (140 * 3600))
    assert aircraft.step(100) == landed


def test_hold_keeps_altitude_and_repeats_without_reset() -> None:
    """TC-SIM-06: A full simulated hold orbit returns to its entry point."""
    initial = AircraftState(28.49, -81.35, 450, 60, 0, 60)
    aircraft = Aircraft(initial, [(28.5383, -81.3792)])
    aircraft.loiter()
    quarter_orbit_s = math.tau * 500 / 60 / 4

    quarter = aircraft.step(quarter_orbit_s)
    aircraft.loiter()
    full = aircraft.step(3 * quarter_orbit_s)

    assert quarter.phase == full.phase == "loiter"
    assert quarter.alt_m == full.alt_m == initial.alt_m
    assert distance_m(initial.position, quarter.position) == pytest.approx(500 * math.sqrt(2))
    assert distance_m(initial.position, full.position) < 1e-5
    assert full.battery_pct < quarter.battery_pct < initial.battery_pct
    assert aircraft.route == ()


@pytest.mark.parametrize("dt_s", [-1.0, math.nan, math.inf])
def test_bad_timestep_keeps_snapshot(dt_s: float) -> None:
    """TC-SIM-07: Invalid clock advances leave aircraft state intact."""
    initial = AircraftState(0, 0, 60, 60, 90, 70)
    aircraft = Aircraft(initial)

    with pytest.raises(ValueError, match="dt_s"):
        aircraft.step(dt_s)

    assert aircraft.state is initial
    assert aircraft.step(0) is initial


def test_battery_injection_keeps_position_and_stops_at_zero() -> None:
    """TC-SIM-08: Battery updates preserve position and mark sudden depletion."""
    initial = AircraftState(0, 0, 60, 60, 90, 70)
    aircraft = Aircraft(initial)

    with pytest.raises(ValueError, match="battery_pct"):
        aircraft.set_battery_pct(-1)
    assert aircraft.state is initial

    aircraft.set_battery_pct(20)
    assert aircraft.state.position == initial.position
    assert aircraft.state.battery_pct == 20
    aircraft.set_battery_pct(0)
    assert aircraft.step(0.1).phase == "depleted"
    assert aircraft.state.position == initial.position


@pytest.mark.parametrize(
    ("start", "end", "heading"),
    [((0, 179.9), (0, -179.9), 90), ((90, 0), (89.8, 90), 90)],
)
def test_geometry_uses_short_great_circle(start: Waypoint, end: Waypoint, heading: float) -> None:
    """TC-SIM-09: Geometry crosses the antimeridian and handles a polar departure."""
    expected_distance = EARTH_RADIUS_M * math.radians(0.2)
    assert distance_m(start, end) == pytest.approx(expected_distance)
    assert bearing_deg(start, end) == pytest.approx(heading)
    assert destination(start, heading, expected_distance) == pytest.approx(end)
