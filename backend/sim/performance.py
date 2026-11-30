"""Shared timing and energy assumptions for the synthetic aircraft."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

DEFAULT_CRUISE_SPEED_MPS = 60.0
DEFAULT_BATTERY_KWH = 140.0
DESCENT_SPEED_MPS = 6.0
POWER_KW = 200.0


@dataclass(frozen=True)
class RecoveryAllowances:
    """Reviewed proxy planning buffers; these do not model aircraft turn dynamics.

    All additional time is charged at the simulator's constant 200 kW draw.
    Zero is permitted for an explicitly disabled component.
    """

    turn_delay_s: float = 15.0
    landing_allowance_s: float = 20.0
    hold_allowance_s: float = 30.0

    def __post_init__(self) -> None:
        for name in ("turn_delay_s", "landing_allowance_s", "hold_allowance_s"):
            value = getattr(self, name)
            if (
                isinstance(value, bool)
                or not isinstance(value, int | float)
                or not isfinite(value)
                or value < 0
            ):
                raise ValueError(f"{name} must be finite and nonnegative")
        if not isfinite(self.total_s):
            raise ValueError("total recovery allowance must be finite")

    @property
    def total_s(self) -> float:
        return self.turn_delay_s + self.landing_allowance_s + self.hold_allowance_s


@dataclass(frozen=True)
class AircraftPerformance:
    """Constant-speed, constant-power model across flight phases."""

    cruise_speed_mps: float
    battery_kwh: float
    allowances: RecoveryAllowances | None = None

    def __post_init__(self) -> None:
        if not isfinite(self.cruise_speed_mps) or self.cruise_speed_mps <= 0:
            raise ValueError("cruise_speed_mps must be finite and positive")
        if not isfinite(self.battery_kwh) or self.battery_kwh <= 0:
            raise ValueError("battery_kwh must be finite and positive")

    @property
    def drain_pct_per_s(self) -> float:
        return POWER_KW * 100 / 3600 / self.battery_kwh

    @property
    def planning_margin_s(self) -> float:
        """Extra budget above the direct-flight simulator timing lower bound."""
        return self.allowances.total_s if self.allowances is not None else 0.0

    @property
    def planning_margin_pct(self) -> float:
        """Charge the entire margin using the same draw as actual simulation ticks."""
        return self.planning_margin_s * self.drain_pct_per_s

    def travel_time_s(self, distance_m: float) -> float:
        return distance_m / self.cruise_speed_mps

    def descent_time_s(self, alt_m: float) -> float:
        return alt_m / DESCENT_SPEED_MPS
