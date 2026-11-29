from __future__ import annotations

import math
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from backend.planner import PlanGenerator, Site
from backend.sim.aircraft import Aircraft, AircraftState


def test_estimates_time_and_energy_independently_of_site_status() -> None:
    """TC-PLN-01: ETA includes travel and descent, with constant draw through landing."""
    state = AircraftState(0, 0, 120, 40, 90, 80)
    planner = PlanGenerator(cruise_speed_mps=40, battery_kwh=100, reserve_pct=20)
    closed = Site("site_A", 0, 0.01, status="closed")
    unknown = Site("site_B", closed.lat, closed.lon)

    plans = planner.generate(state, [closed, unknown])
    expected_eta = (6_371_000 * math.radians(0.01)) / 40 + 120 / 6
    expected_energy = 80 - (200 * expected_eta / 3600) / 100 * 100

    assert [plan.plan_id for plan in plans] == ["recovery_A", "recovery_B"]
    assert [plan.site for plan in plans] == ["site_A", "site_B"]
    for plan in plans:
        assert plan.route == ((0, 0.01),)
        assert plan.eta_s == pytest.approx(expected_eta)
        assert plan.energy_end_pct == pytest.approx(expected_energy)
        assert plan.reachable
    assert unknown.status == "unknown"


def test_s5_alternate_b_meets_reserve_but_c_does_not() -> None:
    """TC-PLN-02: At the S5 notices, B can land with reserve and C cannot."""
    scenarios_path = Path(__file__).resolve().parents[2] / "data/scenarios/scenarios.yaml"
    scenario_data = yaml.safe_load(scenarios_path.read_text(encoding="utf-8"))
    scenario = next(item for item in scenario_data["scenarios"] if item["id"].startswith("S5_"))
    sites = {
        site_id: Site(site_id, fields["lat"], fields["lon"])
        for site_id, fields in scenario_data["sites"].items()
    }
    config = scenario_data["aircraft"]
    performance = {key: config[key] for key in ("cruise_speed_mps", "battery_kwh")}
    initial = AircraftState(28.49, -81.35, 450, config["cruise_speed_mps"], 0, **scenario["init"])
    aircraft = Aircraft(initial, [sites["site_A"].position], **performance)
    state = aircraft.step(scenario["events"][-1]["t"])
    planner = PlanGenerator(reserve_pct=config["reserve_pct"], **performance)

    ready_sites = [
        replace(sites[event["site"]], status="ready")
        for event in scenario["events"]
        if event["type"] == "site_ready"
    ]
    plans = {plan.site: plan for plan in planner.generate(state, ready_sites)}

    assert plans["site_C"].reachable is False
    assert 0 < plans["site_C"].energy_end_pct < config["reserve_pct"]
    assert plans["site_B"].reachable
    assert plans["site_B"].plan_id == scenario["expected"]["plan"]


def test_reserve_boundary_and_depletion() -> None:
    """TC-PLN-03: Exact reserve qualifies and a power shortfall never qualifies."""
    reserve_pct = 20
    state = AircraftState(0, 0, 0, 60, 0, reserve_pct)
    here = Site("site_A", 0, 0)
    far = Site("site_B", 1, 1)
    here_plan, far_plan = PlanGenerator(reserve_pct=reserve_pct).generate(state, (here, far))

    assert here_plan.reachable
    assert here_plan.eta_s == 0
    assert here_plan.energy_end_pct == reserve_pct
    assert not far_plan.reachable
    assert far_plan.energy_end_pct == 0
    terminal = replace(state, phase="landed")
    assert not PlanGenerator().generate(terminal, [here])[0].reachable
