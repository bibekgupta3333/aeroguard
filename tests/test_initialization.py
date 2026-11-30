"""Standalone fork domain contracts; no live provider or inference required."""

from __future__ import annotations

import json
from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pytest
from pydantic import ValidationError

from backend.runner.initialization import (
    ForkAssumptions,
    GenericSimulationProfile,
    ObservedTrackSnapshot,
    ScenarioInitializer,
    feet_to_m,
    groundtrack_to_heading,
    knots_to_mps,
)
from backend.sim.geometry import destination as point_at_distance

NOW = datetime(2026, 11, 30, 12, tzinfo=UTC)
DESTINATION = (28.5383, -81.3792)


def snapshot(**changes: Any) -> ObservedTrackSnapshot:
    values = {
        "snapshot_id": "snapshot-1",
        "id": "abc123",
        "lat": 28.51,
        "lon": -81.3,
        "track": 90,
        "alt": 1500,
        "gspeed": 100,
        "callsign": "TEST1",
        "observed_at": NOW - timedelta(seconds=5),
        "received_at": NOW,
        "age_s": 5,
        "on_ground": False,
    }
    return ObservedTrackSnapshot(**(values | changes))


def assumptions(**changes: Any) -> ForkAssumptions:
    return ForkAssumptions(**({"proxy_accepted": True, "battery_pct": 80} | changes))


def test_conversions() -> None:
    """TC-FORK-01: Convert aviation units and approximate ground-track heading explicitly."""
    assert feet_to_m(1000) == pytest.approx(304.8)
    assert knots_to_mps(100) == pytest.approx(51.4444444444)
    assert groundtrack_to_heading(360) == 0
    assert groundtrack_to_heading(90) == 90
    for conversion in (feet_to_m, knots_to_mps, groundtrack_to_heading):
        with pytest.raises(ValueError):
            conversion(float("nan"))
    with pytest.raises(ValueError):
        groundtrack_to_heading(-1)


@pytest.mark.parametrize("age", [0, 15, 15.0001])
def test_freshness_boundary(age: float) -> None:
    """TC-FORK-02: Accept the inclusive 15-second boundary without consulting a clock."""
    observation = snapshot(age_s=age, observed_at=NOW - timedelta(seconds=age))
    initializer = ScenarioInitializer(GenericSimulationProfile())
    if age > 15:
        with pytest.raises(ValueError, match="age"):
            initializer.initialize(observation, assumptions(), destination=DESTINATION)
    else:
        assert (
            initializer.initialize(observation, assumptions(), destination=DESTINATION).observation
            == observation
        )


@pytest.mark.parametrize(
    "changes,reason",
    [
        ({"on_ground": True}, "airborne"),
        ({"on_ground": None}, "airborne"),
        ({"track": None}, "required"),
        ({"alt": None}, "required"),
        ({"gspeed": None}, "required"),
        ({"alt": -1}, "altitude"),
        ({"alt": 3001}, "altitude"),
        ({"gspeed": 150.01}, "groundspeed"),
        ({"lat": 29.5}, "envelope"),
    ],
)
def test_ineligible_observations(changes: dict[str, Any], reason: str) -> None:
    """TC-FORK-03: Reject unsupported, unknown, ground, or incomplete observations."""
    with pytest.raises(ValueError, match=reason):
        ScenarioInitializer(GenericSimulationProfile()).initialize(
            snapshot(**changes), assumptions(), destination=DESTINATION
        )


@pytest.mark.parametrize(
    "changes",
    [
        {"lat": float("nan")},
        {"lon": 181},
        {"track": float("inf")},
        {"track": -1},
        {"gspeed": -1},
        {"age_s": -1},
        {"age_s": float("inf")},
        {"alt": "ground"},
        {"altitude_datum": "AGL"},
        {"provider": "other"},
        {"on_ground": 0},
        {"observed_at": NOW.replace(tzinfo=None)},
        {"received_at": NOW.replace(tzinfo=None)},
        {"observed_at": NOW + timedelta(seconds=1)},
        {"age_s": 4},
        {"provider_snapshot_at": NOW + timedelta(seconds=1)},
    ],
)
def test_invalid_snapshot(changes: dict[str, Any]) -> None:
    """TC-FORK-04: Reject bad numbers, wrong datum, and inconsistent observation timelines."""
    with pytest.raises(ValidationError):
        snapshot(**changes)


@pytest.mark.parametrize(
    "changes",
    [
        {"proxy_accepted": False},
        {"proxy_accepted": 1},
        {"battery_pct": -0.01},
        {"battery_pct": 100.01},
        {"battery_pct": float("nan")},
        {"altitude_m": 119.99},
        {"altitude_m": 500.01},
        {"speed_mps": 19.99},
        {"speed_mps": 70.01},
        {"pilot_status": "UNKNOWN"},
        {"atc_status": "UNKNOWN"},
        {"extra": True},
    ],
)
def test_invalid_assumptions(changes: dict[str, Any]) -> None:
    """TC-FORK-05: Require acceptance and bounded explicit synthetic inputs."""
    with pytest.raises(ValidationError):
        assumptions(**changes)
    with pytest.raises(ValidationError):
        ForkAssumptions(battery_pct=80)


def test_proxy_state_provenance_and_determinism() -> None:
    """TC-FORK-06: Preserve observations while deterministically selecting proxy state."""
    observation = snapshot(aircraft_type="A320", provider_snapshot_at=NOW, time_assumption="feed")
    selected = assumptions(pilot_status="UNRESPONSIVE", atc_status="LOST")
    profile = GenericSimulationProfile()
    initializer = ScenarioInitializer(profile)
    first = initializer.initialize(observation, selected, destination=DESTINATION)
    second = initializer.initialize(observation, selected, destination=DESTINATION)
    assert first == second
    assert first.model_dump(mode="json") == second.model_dump(mode="json")
    assert first.initial_route == (DESTINATION,)
    assert first.aircraft_state.position == (observation.lat, observation.lon)
    assert first.aircraft_state.alt_m == 240
    assert first.aircraft_state.speed_mps == 60
    assert first.observed_altitude_m == pytest.approx(457.2)
    assert first.observed_groundspeed_mps == pytest.approx(51.4444444444)
    assert "not_faithful" in first.provenance["aircraft_type"]
    assert "operator_assumed" in first.provenance["alt_m"]
    assert "operator_assumed" in first.provenance["pilot_status"]
    assert "wind_free" in first.provenance["heading_deg"]
    dumped = json.loads(json.dumps(first.model_dump(mode="json")))
    assert dumped["aircraft_state"]["alt_m"] == 240
    assert dumped["profile"]["battery_kwh"] == 140
    assert dumped["observation"]["provider_snapshot_at"].endswith("Z")
    first.provenance["alt_m"] = "tampered"
    assert first.provenance["alt_m"] != "tampered"
    for model, field, value in (
        (first, "initial_route", ()),
        (observation, "alt", 2000),
        (selected, "battery_pct", 10),
        (profile, "battery_kwh", 200),
    ):
        with pytest.raises(ValidationError, match="frozen"):
            setattr(model, field, value)
    with pytest.raises(FrozenInstanceError):
        first.aircraft_state.alt_m = 500


@pytest.mark.parametrize(
    "alt,speed,battery,height,proxy_speed",
    [(0, 0, 0, 120, 20), (3000, 150, 100, 500, 70), (1000, 80, 31, 240, 60)],
)
def test_inclusive_envelope_and_assumption_bounds(
    alt: int, speed: float, battery: float, height: float, proxy_speed: float
) -> None:
    """TC-FORK-07: Include numeric boundaries and the S5 synthetic low-energy state."""
    result = ScenarioInitializer(GenericSimulationProfile()).initialize(
        snapshot(alt=alt, gspeed=speed),
        assumptions(battery_pct=battery, altitude_m=height, speed_mps=proxy_speed),
        destination=DESTINATION,
    )
    assert result.aircraft_state.battery_pct == battery
    assert result.aircraft_state.alt_m == height
    assert result.aircraft_state.speed_mps == proxy_speed


def test_fixed_profile_and_utc_normalization() -> None:
    """TC-FORK-08: Prevent profile widening and normalize aware timestamps to UTC."""
    profile = GenericSimulationProfile()
    assert (profile.radius_nm, profile.max_observation_age_s) == (35, 15)
    assert (profile.cruise_speed_mps, profile.reserve_pct) == (60, 20)
    for field, value in (("radius_nm", 36), ("max_observation_age_s", 16), ("battery_kwh", 200)):
        with pytest.raises(ValidationError):
            GenericSimulationProfile(**{field: value})
    offset = timezone(timedelta(hours=-5))
    observation = snapshot(received_at=NOW.astimezone(offset))
    assert observation.received_at.tzinfo == UTC


@pytest.mark.parametrize("distance_delta", [-0.01, 0.01])
def test_radial_envelope(distance_delta: float) -> None:
    """TC-FORK-09: Enforce the 35 NM radial envelope for origin and destination."""
    profile = GenericSimulationProfile()
    point = point_at_distance(profile.reference, 90, 35 * 1852 + distance_delta)
    initializer = ScenarioInitializer(profile)
    for observation, target in (
        (snapshot(lat=point[0], lon=point[1]), DESTINATION),
        (snapshot(), point),
    ):
        if distance_delta > 0:
            with pytest.raises(ValueError, match="envelope"):
                initializer.initialize(observation, assumptions(), destination=target)
        else:
            initializer.initialize(observation, assumptions(), destination=target)


@pytest.mark.parametrize("target", [(float("nan"), -81.3), (91, -81.3), (28.5, 181)])
def test_invalid_destination(target: tuple[float, float]) -> None:
    """TC-FORK-10: Reject malformed mission coordinates before constructing a state."""
    with pytest.raises(ValueError, match="waypoint"):
        ScenarioInitializer(GenericSimulationProfile()).initialize(
            snapshot(), assumptions(), destination=target
        )
