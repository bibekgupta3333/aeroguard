from __future__ import annotations

from dataclasses import FrozenInstanceError, asdict, replace

import pytest

from backend.decision.fallback import FallbackPolicy
from backend.decision.schemas import Action, DecisionRequest
from backend.planner.generator import CandidatePlan, PlanGenerator, Site
from backend.sim.aircraft import Aircraft, AircraftState
from backend.sim.performance import AircraftPerformance, RecoveryAllowances


def test_default_planning_is_unchanged_and_allowances_are_opt_in() -> None:
    """TC-PLN-ALLOW-01: default timing and energy retain the constant-draw baseline."""
    state = AircraftState(28.51, -81.3, 240, 60, 90, 85)
    site = Site("site_A", 28.52, -81.31)
    baseline = PlanGenerator().generate(state, [site])[0]
    zero = PlanGenerator(allowances=RecoveryAllowances(0, 0, 0)).generate(state, [site])[0]
    assert baseline.eta_s == zero.eta_s == baseline.direct_airtime_s
    assert baseline.energy_end_pct == zero.energy_end_pct
    assert baseline.reachable == zero.reachable
    assert baseline.planning_margin_s == baseline.planning_margin_pct == 0
    assert baseline.recovery_allowances is None
    # Existing positional callers can omit every new metadata field.
    assert CandidatePlan("recovery_A", site.id, (site.position,), 1, 80, True).reachable


def test_reviewed_allowances_add_every_component_to_time_and_energy() -> None:
    """TC-PLN-ALLOW-02: opt-in buffers add 65 seconds at the shared simulator draw."""
    state = AircraftState(28.51, -81.3, 240, 60, 90, 85)
    site = Site("site_A", 28.52, -81.31)
    allowances = RecoveryAllowances()
    performance = AircraftPerformance(60, 140, allowances)
    baseline = PlanGenerator().generate(state, [site])[0]
    guarded = PlanGenerator(allowances=allowances).generate(state, [site])[0]
    assert allowances.total_s == 65
    assert performance.planning_margin_s == guarded.planning_margin_s == 65
    assert guarded.eta_s == baseline.eta_s + 65
    assert guarded.direct_airtime_s == baseline.eta_s
    assert guarded.planning_margin_pct == performance.planning_margin_pct
    assert guarded.energy_end_pct == pytest.approx(
        baseline.energy_end_pct - 65 * performance.drain_pct_per_s
    )
    assert asdict(guarded)["recovery_allowances"] == {
        "turn_delay_s": 15,
        "landing_allowance_s": 20,
        "hold_allowance_s": 30,
    }


@pytest.mark.parametrize("component", ["turn_delay_s", "landing_allowance_s", "hold_allowance_s"])
def test_each_allowance_component_is_charged(component: str) -> None:
    """TC-PLN-ALLOW-03: no allowance component can be omitted from the energy budget."""
    allowances = replace(RecoveryAllowances(0, 0, 0), **{component: 30})
    state = AircraftState(0, 0, 0, 60, 0, 85)
    plan = PlanGenerator(allowances=allowances).generate(state, [Site("site_A", 0, 0)])[0]
    assert plan.eta_s == plan.planning_margin_s == 30
    assert plan.direct_airtime_s == 0
    assert plan.energy_end_pct == pytest.approx(
        85 - 30 * AircraftPerformance(60, 140).drain_pct_per_s
    )


def test_allowances_flip_reserve_eligibility_and_keep_exact_boundary() -> None:
    """TC-PLN-ALLOW-04: guarded reserve qualifies exactly; a shortfall is rejected."""
    state = AircraftState(0, 0, 0, 60, 0, 22)
    site = Site("site_A", 0, 0, "ready")
    assert PlanGenerator().generate(state, [site])[0].reachable
    guarded = PlanGenerator(allowances=RecoveryAllowances()).generate(state, [site])[0]
    assert 0 < guarded.energy_end_pct < 20
    assert not guarded.reachable
    # 36 seconds at 200 kW with a 100 kWh battery costs exactly two percent.
    boundary = PlanGenerator(battery_kwh=100, allowances=RecoveryAllowances(36, 0, 0))
    exact = boundary.generate(state, [site])[0]
    assert exact.energy_end_pct == 20
    assert exact.reachable
    assert not boundary.generate(replace(state, battery_pct=21.999), [site])[0].reachable


def test_low_energy_uses_existing_fallback_without_assuming_site_readiness() -> None:
    """TC-PLN-ALLOW-05: a margin-induced reserve shortfall invokes the existing hold policy."""
    state = AircraftState(0, 0, 0, 60, 0, 22)
    site = Site("site_A", 0, 0, "ready")

    def request(planner: PlanGenerator, status: str = "ready") -> DecisionRequest:
        return DecisionRequest(
            0,
            0,
            state,
            "UNRESPONSIVE",
            "LOST",
            (),
            tuple(planner.generate(state, [site])),
            {site.id: status},
            20,
        )

    policy = FallbackPolicy()
    assert policy.choose(request(PlanGenerator())).action == Action.SELECT_PLAN
    held = policy.choose(request(PlanGenerator(allowances=RecoveryAllowances())))
    assert held.action == Action.LOITER and held.squawk == "7700"
    assert policy.choose(request(PlanGenerator(), "unknown")).action == Action.LOITER


@pytest.mark.parametrize("component", ["turn_delay_s", "landing_allowance_s", "hold_allowance_s"])
@pytest.mark.parametrize("invalid", [-1, float("nan"), float("inf"), -float("inf"), True, "15"])
def test_allowances_reject_invalid_values(component: str, invalid: object) -> None:
    """TC-PLN-ALLOW-06: allowance times must be finite numeric values at least zero."""
    with pytest.raises(ValueError, match="finite and nonnegative"):
        RecoveryAllowances(**{component: invalid})


def test_allowances_are_frozen_and_reject_overflowing_total() -> None:
    """TC-PLN-ALLOW-07: reviewed buffers cannot mutate or sum to infinity."""
    allowances = RecoveryAllowances()
    with pytest.raises(FrozenInstanceError):
        allowances.turn_delay_s = 0
    with pytest.raises(ValueError, match="total recovery allowance"):
        RecoveryAllowances(1e308, 1e308, 0)


@pytest.mark.parametrize("field", ["cruise_speed_mps", "battery_kwh"])
@pytest.mark.parametrize("invalid", [0, -1, float("nan"), float("inf")])
def test_physical_performance_rejects_zero_negative_and_nonfinite(
    field: str, invalid: float
) -> None:
    """TC-PLN-ALLOW-08: physical speed and capacity must remain finite and positive."""
    values = {"cruise_speed_mps": 60, "battery_kwh": 140, field: invalid}
    with pytest.raises(ValueError, match="finite and positive"):
        AircraftPerformance(**values)
    with pytest.raises(ValueError, match="finite and positive"):
        PlanGenerator(**values, allowances=RecoveryAllowances())


def test_actual_simulation_time_and_energy_stay_below_guarded_estimate() -> None:
    """TC-PLN-ALLOW-09: actual constant-draw flight fits inside the conservative budget."""
    state = AircraftState(28.51, -81.3, 240, 60, 90, 85)
    site = Site("site_A", 28.52, -81.31)
    plan = PlanGenerator(allowances=RecoveryAllowances()).generate(state, [site])[0]
    aircraft = Aircraft(state, plan.route)
    actual = aircraft.step(plan.direct_airtime_s + 1)
    assert actual.phase == "landed"
    assert actual.battery_pct == pytest.approx(
        state.battery_pct - plan.direct_airtime_s * AircraftPerformance(60, 140).drain_pct_per_s
    )
    assert actual.battery_pct >= plan.energy_end_pct
    assert actual.battery_pct - plan.energy_end_pct == pytest.approx(plan.planning_margin_pct)


def test_depleted_and_terminal_states_remain_ineligible_with_allowances() -> None:
    """TC-PLN-ALLOW-10: margins cannot make a depleted or terminal aircraft eligible."""
    planner = PlanGenerator(reserve_pct=0, allowances=RecoveryAllowances())
    state = AircraftState(0, 0, 120, 60, 0, 0)
    plan = planner.generate(state, [Site("site_A", 0, 0)])[0]
    assert not plan.reachable and plan.energy_end_pct == 0
    assert not planner.generate(
        replace(state, phase="landed", battery_pct=85), [Site("site_A", 0, 0)]
    )[0].reachable
