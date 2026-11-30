"""Read-only adsb.fi traffic and traffic advisories near Orlando."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from time import monotonic
from typing import Literal

import httpx
from fastapi import APIRouter, Response
from pydantic import AwareDatetime, BaseModel, Field, ValidationError

from backend.sim.geometry import distance_m

ORLANDO = (28.51, -81.3)
FEED_RADIUS_NM = 35
WATCH_RADIUS_NM = 5
METERS_PER_NM = 1852
MAX_FLIGHTS = 20
REFRESH_SECONDS = 10
FAILURE_BACKOFF_SECONDS = 60
POSITIONS_URL = (
    f"https://opendata.adsb.fi/api/v3/lat/{ORLANDO[0]}/lon/{ORLANDO[1]}/dist/{FEED_RADIUS_NM}"
)
TrafficStatus = Literal["ok", "rate_limited", "unavailable"]


class AdsbPosition(BaseModel):
    hex: str = Field(min_length=1, max_length=16)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    track: float | None = Field(default=None, ge=0, le=360)
    alt_baro: int | Literal["ground"] | None = None
    gs: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    flight: str | None = Field(default=None, max_length=24)
    seen_pos: float = Field(ge=0, le=60)


class AircraftPosition(BaseModel):
    id: str
    lat: float
    lon: float
    track: float | None
    alt: int | None
    gspeed: float | None
    callsign: str | None


class TrafficAdvisory(BaseModel):
    decision: Literal["review_nearby", "monitor_area", "no_recent_reports", "feed_unavailable"]
    reference_lat: float = ORLANDO[0]
    reference_lon: float = ORLANDO[1]
    watch_radius_nm: int = WATCH_RADIUS_NM
    nearby_count: int = 0
    nearest_id: str | None = None
    nearest_distance_nm: float | None = None


class TrafficSnapshot(BaseModel):
    status: TrafficStatus
    aircraft: list[AircraftPosition] = Field(default_factory=list)
    fetched_at: AwareDatetime | None = None
    refresh_seconds: Literal[10] = REFRESH_SECONDS

    advisory: TrafficAdvisory = Field(
        default_factory=lambda: TrafficAdvisory(decision="feed_unavailable")
    )


# ---------- pure functions ----------


def range_nm(position: AircraftPosition) -> float:
    return distance_m(ORLANDO, (position.lat, position.lon)) / METERS_PER_NM


def advise_traffic(status: TrafficStatus, positions: list[AircraftPosition]) -> TrafficAdvisory:
    if status != "ok":
        return TrafficAdvisory(decision="feed_unavailable")
    if not positions:
        return TrafficAdvisory(decision="no_recent_reports")
    ranked = [(range_nm(position), position.id) for position in positions]
    nearest_range, nearest_id = min(ranked)
    nearby = sum(distance <= WATCH_RADIUS_NM for distance, _ in ranked)
    return TrafficAdvisory(
        decision="review_nearby" if nearby else "monitor_area",
        nearby_count=nearby,
        nearest_id=nearest_id,
        nearest_distance_nm=round(nearest_range, 2),
    )


def pick_aircraft(rows: list[object]) -> list[AircraftPosition]:
    positions: dict[str, AircraftPosition] = {}
    for row in rows:
        try:
            position = AdsbPosition.model_validate(row)
        except ValidationError:
            continue
        if position.hex in positions:
            continue
        positions[position.hex] = AircraftPosition(
            id=position.hex,
            lat=position.lat,
            lon=position.lon,
            track=position.track,
            alt=position.alt_baro if isinstance(position.alt_baro, int) else None,
            gspeed=position.gs,
            callsign=(position.flight or "").strip() or None,
        )
    return sorted(positions.values(), key=lambda position: (range_nm(position), position.id))


class AdsbTraffic:
    """Share one short-lived snapshot across dashboard tabs."""

    def __init__(
        self,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self._transport = transport
        self._clock = clock
        self._lock = asyncio.Lock()
        self._last: TrafficSnapshot | None = None
        self._refresh_at = 0.0

    async def snapshot(self) -> TrafficSnapshot:
        async with self._lock:
            if self._last is None or self._clock() >= self._refresh_at:
                self._last = await self._fetch()
                delay = REFRESH_SECONDS if self._last.status == "ok" else FAILURE_BACKOFF_SECONDS
                self._refresh_at = self._clock() + delay
            return self._last

    async def _fetch(self) -> TrafficSnapshot:
        try:
            async with httpx.AsyncClient(
                transport=self._transport, timeout=5, trust_env=False
            ) as client:
                response = await client.get(POSITIONS_URL, headers={"Accept": "application/json"})
            if response.status_code == 429:
                return TrafficSnapshot(status="rate_limited")
            response.raise_for_status()
            body = response.json()
        except (httpx.HTTPError, ValueError, RecursionError):
            return TrafficSnapshot(status="unavailable")
        if not isinstance(body, dict) or not isinstance(rows := body.get("ac"), list):
            return TrafficSnapshot(status="unavailable")
        now = datetime.now(UTC)
        positions = pick_aircraft(rows)
        return TrafficSnapshot(
            status="ok",
            aircraft=positions[:MAX_FLIGHTS],
            fetched_at=now,
            advisory=advise_traffic("ok", positions),
        )


def build_traffic_router(service: AdsbTraffic) -> APIRouter:
    router = APIRouter(prefix="/api")

    @router.get("/traffic")
    async def traffic(response: Response) -> TrafficSnapshot:
        response.headers["Cache-Control"] = "no-store"
        return await service.snapshot()

    return router
