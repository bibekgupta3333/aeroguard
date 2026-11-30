"""Pure, explicit boundary between ADS-B observations and a fictional eVTOL proxy."""

from __future__ import annotations

from datetime import UTC, datetime
from math import isfinite
from typing import Annotated, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    computed_field,
    field_validator,
    model_validator,
)

from backend.sim.aircraft import AircraftState
from backend.sim.geometry import distance_m, validate_waypoint


# ---------- pure functions ----------
def feet_to_m(feet: float) -> float:
    """Convert barometric feet without changing the altitude datum."""
    if not isfinite(feet):
        raise ValueError("feet must be finite")
    return feet * 0.3048


def knots_to_mps(knots: float) -> float:
    """Convert observed ground velocity; this does not establish airspeed."""
    if not isfinite(knots):
        raise ValueError("knots must be finite")
    return knots * 1852 / 3600


def groundtrack_to_heading(track: float) -> float:
    """Approximate heading by ground track under an explicit wind-free assumption."""
    if not isfinite(track) or not 0 <= track <= 360:
        raise ValueError("ground track must be in [0, 360]")
    return track % 360


class ObservedTrackSnapshot(BaseModel):
    """Provider observation, with UTC timestamps and original aviation units.

    The parent service validates timestamp ordering and computes total age including
    cache time. No clock is read here. Barometric altitude is never interpreted as AGL.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    snapshot_id: str = Field(min_length=1)
    id: str = Field(min_length=1)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    track: float | None = Field(default=None, ge=0, le=360)
    alt: int | None = None
    gspeed: float | None = Field(default=None, ge=0)
    callsign: str | None = None
    observed_at: AwareDatetime
    received_at: AwareDatetime
    age_s: float = Field(ge=0)
    on_ground: bool | None = Field(default=None, strict=True)
    aircraft_type: str | None = None
    provider: Literal["adsb.fi"] = "adsb.fi"
    altitude_datum: Literal["barometric"] = "barometric"
    provider_snapshot_at: AwareDatetime | None = None
    time_assumption: str | None = None

    @field_validator("observed_at", "received_at", "provider_snapshot_at")
    @classmethod
    def normalize_utc(cls, value: datetime | None) -> datetime | None:
        return value.astimezone(UTC) if value is not None else None

    @model_validator(mode="after")
    def validate_timeline(self) -> Self:
        elapsed = (self.received_at - self.observed_at).total_seconds()
        if elapsed < 0:
            raise ValueError("observed_at cannot be after received_at")
        if elapsed > self.age_s + 1e-6:
            raise ValueError("age_s cannot understate observation age at receipt")
        if self.provider_snapshot_at is not None and not (
            self.observed_at <= self.provider_snapshot_at <= self.received_at
        ):
            raise ValueError("provider snapshot must be between observation and receipt")
        return self


class ForkAssumptions(BaseModel):
    """Operator-selected synthetic state, never facts inferred from ADS-B.

    The parent validates destination_site against its catalogue. Height is measured
    above a fictional zero-elevation landing surface, unrelated to observed pressure.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    proxy_accepted: Annotated[bool, Field(strict=True)]
    battery_pct: float = Field(ge=0, le=100)
    altitude_m: float = Field(default=240, ge=120, le=500)
    speed_mps: float = Field(default=60, ge=20, le=70)
    pilot_status: Literal["RESPONSIVE", "UNRESPONSIVE"] = "RESPONSIVE"
    atc_status: Literal["CONNECTED", "LOST"] = "CONNECTED"
    destination_site: str = Field(default="site_A", min_length=1)

    @field_validator("proxy_accepted")
    @classmethod
    def require_acceptance(cls, value: bool) -> bool:
        if not value:
            raise ValueError("explicit generic eVTOL proxy acceptance is required")
        return value


class GenericSimulationProfile(BaseModel):
    """Fixed reviewed Orlando proxy; observed aircraft type implies no fidelity."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    aircraft_type: Literal["generic_evtol"] = "generic_evtol"
    reference: tuple[Literal[28.51], Literal[-81.3]] = (28.51, -81.3)
    radius_nm: Literal[35] = 35
    max_observation_age_s: Literal[15] = 15
    max_observed_speed_knots: Literal[150] = 150
    max_observed_altitude_ft: Literal[3000] = 3000
    battery_kwh: Literal[140] = 140
    cruise_speed_mps: Literal[60] = 60
    reserve_pct: Literal[20] = 20
    altitude_datum: Literal["height_above_fictional_zero_elevation"] = (
        "height_above_fictional_zero_elevation"
    )


class ScenarioInitialization(BaseModel):
    """Immutable replayable inputs and mission, with separate observed quantities."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    observation: ObservedTrackSnapshot
    assumptions: ForkAssumptions
    profile: GenericSimulationProfile
    aircraft_state: AircraftState
    initial_route: tuple[tuple[float, float], ...]
    observed_altitude_m: float
    observed_groundspeed_mps: float

    @computed_field
    @property
    def provenance(self) -> dict[str, str]:
        """Return fresh metadata so callers cannot mutate the initialization record."""
        return {
            "position": "observed_adsb.fi",
            "heading_deg": "observed_ground_track_wind_free_approximation",
            "observed_altitude_m": "observed_barometric_feet_converted_to_metres_not_AGL",
            "observed_groundspeed_mps": "observed_knots_converted_to_mps_not_airspeed",
            "alt_m": "operator_assumed_height_above_fictional_zero_elevation",
            "speed_mps": "operator_assumed_generic_proxy_speed",
            "battery_pct": "operator_assumed_synthetic_energy",
            "pilot_status": "operator_assumed_synthetic_pilot_state",
            "atc_status": "operator_assumed_synthetic_comms_state",
            "destination": "parent_catalogue_fictional_site",
            "aircraft_type": "accepted_generic_evtol_proxy_not_faithful_aircraft_model",
        }


class ScenarioInitializer:
    """Construct independent simulated state without I/O, clocks, or inference."""

    def __init__(self, profile: GenericSimulationProfile) -> None:
        self.profile = profile

    def initialize(
        self,
        observation: ObservedTrackSnapshot,
        assumptions: ForkAssumptions,
        *,
        destination: tuple[float, float],
    ) -> ScenarioInitialization:
        profile = self.profile
        if observation.age_s > profile.max_observation_age_s:
            raise ValueError("observation age exceeds 15 seconds")
        if observation.on_ground is not False:
            raise ValueError("observation must be confirmed airborne")
        if observation.track is None or observation.gspeed is None or observation.alt is None:
            raise ValueError("observed track, groundspeed and barometric altitude are required")
        if not 0 <= observation.alt <= profile.max_observed_altitude_ft:
            raise ValueError("observed barometric altitude must be in [0, 3000] feet")
        if observation.gspeed > profile.max_observed_speed_knots:
            raise ValueError("observed groundspeed exceeds 150 knots")
        origin = (observation.lat, observation.lon)
        validate_waypoint(destination)
        destination = (float(destination[0]), float(destination[1]))
        for position in (origin, destination):
            if distance_m(profile.reference, position) > profile.radius_nm * 1852:
                raise ValueError("position outside the Orlando 35 NM proxy envelope")
        return ScenarioInitialization(
            observation=observation,
            assumptions=assumptions,
            profile=profile,
            aircraft_state=AircraftState(
                lat=observation.lat,
                lon=observation.lon,
                alt_m=assumptions.altitude_m,
                speed_mps=assumptions.speed_mps,
                heading_deg=groundtrack_to_heading(observation.track),
                battery_pct=assumptions.battery_pct,
            ),
            initial_route=(destination,),
            observed_altitude_m=feet_to_m(observation.alt),
            observed_groundspeed_mps=knots_to_mps(observation.gspeed),
        )
