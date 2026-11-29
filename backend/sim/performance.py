"""Shared timing and energy assumptions for the synthetic aircraft."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

DEFAULT_CRUISE_SPEED_MPS = 60.0
DEFAULT_BATTERY_KWH = 140.0
DESCENT_SPEED_MPS = 6.0
POWER_KW = 200.0


@dataclass(frozen=True)
class AircraftPerformance:
    """Constant-speed, constant-power model across flight phases."""

    cruise_speed_mps: float
    battery_kwh: float

    def __post_init__(self) -> None:
        if not isfinite(self.cruise_speed_mps) or self.cruise_speed_mps <= 0:
            raise ValueError("cruise_speed_mps must be finite and positive")
        if not isfinite(self.battery_kwh) or self.battery_kwh <= 0:
            raise ValueError("battery_kwh must be finite and positive")

    @property
    def drain_pct_per_s(self) -> float:
        return POWER_KW * 100 / 3600 / self.battery_kwh

    def travel_time_s(self, distance_m: float) -> float:
        return distance_m / self.cruise_speed_mps

    def descent_time_s(self, alt_m: float) -> float:
        return alt_m / DESCENT_SPEED_MPS
