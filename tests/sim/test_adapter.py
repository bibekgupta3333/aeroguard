from __future__ import annotations

from dataclasses import replace

import pytest

from backend.planner import PlanGenerator, Site
from backend.sim.adapter import MissionAck, MissionAdapter, SimMissionAdapter
from backend.sim.aircraft import Aircraft, AircraftState


def test_plan_acknowledges_install_and_invalid_route_preserves_mission() -> None:
    """TC-ADP-01: A successful ack follows installation and a rejection keeps the route."""
    aircraft = Aircraft(AircraftState(0, 0, 60, 60, 90, 70), [(0, 1)])
    adapter: MissionAdapter = SimMissionAdapter(aircraft)
    plan = PlanGenerator().generate(aircraft.state, [Site("site_B", 0.01, 0, "ready")])[0]

    ack = adapter.apply_plan(plan)
    assert ack == MissionAck("recovery_B", accepted=True)
    assert aircraft.route == plan.route

    rejected = adapter.apply_plan(replace(plan, route=(*plan.route, (91, 0))))
    assert not rejected.accepted
    assert rejected.plan_id == plan.plan_id
    assert rejected.reason == "waypoint latitude and longitude must be finite and in range"
    assert aircraft.route == plan.route

    landed = aircraft.step(plan.eta_s + 1)
    assert landed.phase == "landed"
    assert landed.position == plan.route[-1]
    assert not adapter.apply_plan(plan).accepted
    assert aircraft.state is landed


@pytest.mark.e2e
def test_simulator_diverts_again_mid_mission_and_matches_planner() -> None:
    """TC-ADP-02: Simulator-only recovery re-routes mid-flight and lands at the new site."""
    aircraft = Aircraft(
        AircraftState(28.49, -81.35, 450, 60, 0, 60),
        [(28.5383, -81.3792)],
    )
    planner = PlanGenerator()
    adapter = SimMissionAdapter(aircraft)
    alternate = Site("site_B", 28.4312, -81.3081, "ready")
    replacement = Site("site_C", 28.6024, -81.2001, "ready")

    first_state = aircraft.step(32)
    first_plan = planner.generate(first_state, [alternate])[0]
    assert first_plan.reachable
    assert adapter.apply_plan(first_plan).accepted
    diverting = aircraft.step(58)
    assert diverting.phase == "cruise"
    assert diverting.position != first_state.position

    new_plan = planner.generate(diverting, [replacement])[0]
    assert new_plan.reachable
    assert adapter.apply_plan(new_plan).accepted
    for _ in range(int(new_plan.eta_s * 10)):
        aircraft.step(0.1)
    assert aircraft.state.phase != "landed"
    landed = aircraft.step(0.1)

    assert landed.phase == "landed"
    assert landed.position == replacement.position
    assert landed.battery_pct == pytest.approx(new_plan.energy_end_pct, abs=1e-7)


def test_fallback_hold_can_be_replaced_by_recovery() -> None:
    """TC-ADP-03: A fallback hold can give way to an approved landing route."""
    aircraft = Aircraft(AircraftState(0, 0, 60, 60, 90, 70), [(0, 1)])
    adapter = SimMissionAdapter(aircraft)
    adapter.loiter()
    holding = aircraft.step(1)

    assert holding.phase == "loiter"
    plan = PlanGenerator().generate(holding, [Site("site_B", 0, 0.01, "ready")])[0]
    assert adapter.apply_plan(plan).accepted
    assert aircraft.state.phase == "cruise"
    assert aircraft.step(plan.eta_s).phase == "landed"
