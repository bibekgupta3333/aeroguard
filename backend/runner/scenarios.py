"""Load the synthetic demo catalogue and validate event injections."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.planner import Site
from backend.sim.geometry import Waypoint

EventKind = Literal[
    "atc_comm_lost",
    "pilot_unresponsive",
    "pilot_checkin_ok",
    "site_closed",
    "site_ready",
    "battery_low",
]


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)

    t: float = Field(default=0, ge=0, le=800)
    type: EventKind
    site: str | None = None
    notice: str | None = Field(default=None, min_length=1, max_length=32)
    pct: float | None = Field(default=None, ge=0, le=100)

    @model_validator(mode="after")
    def check_payload(self) -> Self:
        if (self.type in {"site_closed", "site_ready"}) != (self.site is not None):
            raise ValueError("site is required for site events only")
        if (self.type == "battery_low") != (self.pct is not None):
            raise ValueError("pct is required for battery events only")
        return self


@dataclass(frozen=True)
class Scenario:
    id: str
    title: str
    seed: int
    events: tuple[Event, ...]
    expected_decision: str
    expected_plan: str | None
    initial_battery_pct: float


# ---------- pure functions ----------


def route_json(route: tuple[Waypoint, ...]) -> list[dict[str, float]]:
    return [{"lat": lat, "lon": lon} for lat, lon in route]


class ScenarioCatalog:
    def __init__(self, path: Path) -> None:
        data = yaml.safe_load(path.read_text())
        config = data["aircraft"]
        self.cruise_speed_mps = float(config["cruise_speed_mps"])
        self.battery_kwh = float(config["battery_kwh"])
        self.reserve_pct = float(config["reserve_pct"])
        self.sites = {
            site_id: Site(site_id, float(site["lat"]), float(site["lon"]))
            for site_id, site in data["sites"].items()
        }
        self.site_names = {site_id: site["name"] for site_id, site in data["sites"].items()}
        self.normal_site = "site_A"
        self.normal_route = ((28.456, -81.379), self.sites[self.normal_site].position)
        self.scenarios = {
            row["id"]: Scenario(
                row["id"],
                row["title"],
                row["seed"],
                tuple(sorted((Event.model_validate(e) for e in row["events"]), key=lambda e: e.t)),
                row["expected"]["decision"],
                row["expected"].get("plan"),
                float(row.get("init", {}).get("battery_pct", 85)),
            )
            for row in data["scenarios"]
        }
        for scenario in self.scenarios.values():
            for event in scenario.events:
                self.check_event(event)

    def check_event(self, event: Event) -> None:
        if event.site is not None and event.site not in self.sites:
            raise ValueError(f"Unknown site {event.site}")

    def describe(self) -> dict:
        return {
            "sites": [
                {
                    "id": s.id,
                    "lat": s.lat,
                    "lon": s.lon,
                    "name": self.site_names[s.id],
                    "status": s.status,
                }
                for s in self.sites.values()
            ],
            "scenarios": [
                {
                    "id": s.id,
                    "title": s.title,
                    "seed": s.seed,
                    "events": [e.model_dump(exclude_none=True) for e in s.events],
                    "normal_route": route_json(self.normal_route),
                    "expected": {
                        "decision": s.expected_decision,
                        **({"plan": s.expected_plan} if s.expected_plan else {}),
                    },
                }
                for s in self.scenarios.values()
            ],
        }
