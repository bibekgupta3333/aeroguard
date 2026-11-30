"""Read-only adsb.fi traffic and traffic advisories near Orlando."""

from __future__ import annotations

import asyncio
import contextlib
import re
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from math import isfinite
from time import monotonic
from typing import Literal
from uuid import uuid4

import httpx
from fastapi import APIRouter, HTTPException, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, field_validator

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
MAX_SNAPSHOTS = 128
SNAPSHOT_RETENTION_SECONDS = 120
MAX_SOURCE_RECORDS = 4096
OBSERVATION_MAX_AGE_SECONDS = 15
TrafficStatus = Literal["ok", "rate_limited", "unavailable"]


class AdsbPosition(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    hex: str

    @field_validator("hex", mode="before")
    @classmethod
    def normalize_hex(cls, value: object) -> str:
        return normalize_aircraft_id(value)

    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    track: float | None = Field(default=None, ge=0, le=360)
    alt_baro: int | Literal["ground"] | None = None
    gs: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    flight: str | None = Field(default=None, max_length=24)
    seen_pos: float = Field(ge=0, le=60)
    t: str | None = Field(default=None, max_length=16)


class AircraftPosition(BaseModel):
    model_config = ConfigDict(frozen=True, allow_inf_nan=False)

    id: str
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    track: float | None
    alt: int | None
    gspeed: float | None
    callsign: str | None
    snapshot_id: str | None = None
    observed_at: AwareDatetime | None = None
    received_at: AwareDatetime | None = None
    age_s: float | None = Field(default=None, ge=0)
    on_ground: bool | None = None
    aircraft_type: str | None = None
    provider: Literal["adsb.fi"] = "adsb.fi"
    altitude_reference: Literal["barometric", "unknown"] = "unknown"
    alt_unit: Literal["ft"] = "ft"
    gspeed_unit: Literal["knots"] = "knots"
    track_unit: Literal["degrees_true"] = "degrees_true"
    provider_snapshot_at: AwareDatetime | None = None
    time_assumption: Literal["received_at_minus_seen_pos"] | None = None

    @field_validator("id", mode="before")
    @classmethod
    def normalize_id(cls, value: object) -> str:
        return normalize_aircraft_id(value)

    @field_validator("observed_at", "received_at", "provider_snapshot_at")
    @classmethod
    def utc_timestamp(cls, value: datetime | None) -> datetime | None:
        return value.astimezone(UTC) if value is not None else None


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
    snapshot_id: str | None = None
    aircraft: list[AircraftPosition] = Field(default_factory=list)
    fetched_at: AwareDatetime | None = None
    refresh_seconds: Literal[10] = REFRESH_SECONDS

    advisory: TrafficAdvisory = Field(
        default_factory=lambda: TrafficAdvisory(decision="feed_unavailable")
    )


# ---------- pure functions ----------


def normalize_aircraft_id(value: object) -> str:
    if not isinstance(value, str) or re.fullmatch(r"~?[0-9a-fA-F]{6}", value) is None:
        raise ValueError(
            "invalid_aircraft_id: expected six hexadecimal digits, optionally prefixed ~"
        )
    return value.lower()


def provider_timestamp(value: object) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float) or not isfinite(value):
        raise ValueError("invalid_provider_timestamp")
    # readsb uses Unix seconds; compatible v2 responses may use milliseconds.
    seconds = value / 1000 if value >= 100_000_000_000 else value
    try:
        return datetime.fromtimestamp(seconds, UTC)
    except (ValueError, OverflowError, OSError) as exc:
        raise ValueError("invalid_provider_timestamp") from exc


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


def pick_aircraft(
    rows: list[object],
    *,
    snapshot_id: str | None = None,
    received_at: datetime | None = None,
    provider_time: datetime | None = None,
) -> list[AircraftPosition]:
    # A future provider clock cannot establish trustworthy source freshness,
    # even when seen_pos would move an individual report back into the past.
    if provider_time is not None and received_at is not None and provider_time > received_at:
        return []
    positions: dict[str, AircraftPosition] = {}
    for row in rows:
        try:
            position = AdsbPosition.model_validate(row)
        except ValidationError:
            continue
        if position.hex in positions:
            continue
        observed_at = (
            (provider_time or received_at) - timedelta(seconds=position.seen_pos)
            if provider_time or received_at
            else None
        )
        # Future-dated reports cannot establish source freshness.
        age = (received_at - observed_at).total_seconds() if received_at and observed_at else None
        if age is not None and age < 0:
            continue
        positions[position.hex] = AircraftPosition(
            id=position.hex,
            lat=position.lat,
            lon=position.lon,
            track=position.track,
            alt=position.alt_baro if isinstance(position.alt_baro, int) else None,
            gspeed=position.gs,
            callsign=(position.flight or "").strip() or None,
            snapshot_id=snapshot_id,
            observed_at=observed_at,
            received_at=received_at,
            age_s=age,
            on_ground=(None if position.alt_baro is None else position.alt_baro == "ground"),
            aircraft_type=position.t,
            altitude_reference="barometric" if isinstance(position.alt_baro, int) else "unknown",
            provider_snapshot_at=provider_time,
            time_assumption=(
                "received_at_minus_seen_pos" if provider_time is None and received_at else None
            ),
        )
    return sorted(positions.values(), key=lambda position: (range_nm(position), position.id))


@dataclass(frozen=True)
class _Record:
    position: AircraftPosition
    received_clock: float

    def current(self, now: float) -> AircraftPosition:
        age = self.position.age_s
        return self.position.model_copy(
            update={"age_s": age + max(0, now - self.received_clock) if age is not None else None}
        )


class AdsbTraffic:
    """Share bounded observations and coordinate all provider requests in one worker."""

    def __init__(
        self,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = monotonic,
        utcnow: Callable[[], datetime] = lambda: datetime.now(UTC),
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._transport = transport
        self._clock = clock
        self._utcnow = utcnow
        self._sleep = sleep
        self._lock = asyncio.Lock()
        self._last: TrafficSnapshot | None = None
        self._refresh_at = 0.0
        self._next_request_at = 0.0
        self._blocked_until = 0.0
        self._failure_status: TrafficStatus = "unavailable"
        self._radius: dict[str, _Record] = {}
        self._snapshots: OrderedDict[str, tuple[float, dict[str, _Record]]] = OrderedDict()
        self._sources: OrderedDict[str, _Record] = OrderedDict()
        self._selected: OrderedDict[str, tuple[float, _Record | None]] = OrderedDict()

    def _prune(self) -> None:
        now = self._clock()
        while self._snapshots:
            created, _ = next(iter(self._snapshots.values()))
            if (
                len(self._snapshots) <= MAX_SNAPSHOTS
                and now - created <= SNAPSHOT_RETENTION_SECONDS
            ):
                break
            self._snapshots.popitem(last=False)

    async def observation(self, snapshot_id: str, aircraft_id: str) -> AircraftPosition:
        """Resolve a server-issued immutable record; never fetch or trust client coordinates."""
        aircraft_id = normalize_aircraft_id(aircraft_id)
        async with self._lock:
            self._prune()
            if snapshot_id not in self._snapshots:
                raise ValueError("unknown_snapshot: expired or unknown snapshot ID")
            record = self._snapshots[snapshot_id][1].get(aircraft_id)
            if record is None:
                raise ValueError("unknown_aircraft: aircraft ID is absent from this snapshot")
            return self._fresh(record)

    def _fresh(self, record: _Record) -> AircraftPosition:
        position = record.current(self._clock())
        if position.age_s is None:
            raise ValueError("unknown_observation_time: source freshness unavailable")
        if position.age_s > OBSERVATION_MAX_AGE_SECONDS:
            raise ValueError("stale_observation: source position exceeds 15 seconds")
        return position

    async def snapshot(self) -> TrafficSnapshot:
        async with self._lock:
            await self._refresh_radius()
            assert self._last is not None
            if self._last.status != "ok":
                return self._last.model_copy(deep=True)
            positions = [record.current(self._clock()) for record in self._radius.values()]
            return self._last.model_copy(update={"aircraft": positions[:MAX_FLIGHTS]}, deep=True)

    async def _refresh_radius(self) -> None:
        if self._last is None or self._clock() >= self._refresh_at:
            if self._clock() < self._blocked_until:
                self._last = TrafficSnapshot(status=self._failure_status)
                self._radius = {}
                self._refresh_at = self._blocked_until
                return
            self._last = await self._fetch()
            delay = REFRESH_SECONDS if self._last.status == "ok" else FAILURE_BACKOFF_SECONDS
            self._refresh_at = max(self._clock() + delay, self._blocked_until)

    async def selected(self, aircraft_id: str) -> AircraftPosition:
        """Look in the full radius snapshot, then make at most one coordinated ID request."""
        aircraft_id = normalize_aircraft_id(aircraft_id)
        async with self._lock:
            await self._refresh_radius()
            if self._last is not None and self._last.status == "ok":
                record = self._radius.get(aircraft_id)
                if record is not None:
                    return self._fresh(record)
            cached = self._selected.get(aircraft_id)
            if cached is not None and self._clock() < cached[0]:
                if cached[1] is None:
                    raise ValueError("unknown_aircraft: no valid position in selected-ID response")
                return self._fresh(cached[1])
            status, records, _, _ = await self._request(
                f"https://opendata.adsb.fi/api/v2/hex/{aircraft_id}"
            )
            if status != "ok":
                raise ValueError(f"provider_{status}: selected lookup temporarily unavailable")
            record = records.get(aircraft_id)
            self._selected[aircraft_id] = (self._clock() + REFRESH_SECONDS, record)
            self._selected.move_to_end(aircraft_id)
            while len(self._selected) > MAX_SNAPSHOTS:
                self._selected.popitem(last=False)
            if record is None:
                raise ValueError("unknown_aircraft: no valid position in selected-ID response")
            return self._fresh(record)

    def _backoff(self, status: TrafficStatus, response: httpx.Response | None = None) -> None:
        delay = float(FAILURE_BACKOFF_SECONDS)
        if response is not None and (retry := response.headers.get("Retry-After")):
            try:
                seconds = float(retry)
                if isfinite(seconds):
                    delay = max(delay, seconds)
            except ValueError:
                with contextlib.suppress(TypeError, ValueError, OverflowError):
                    delay = max(
                        delay, (parsedate_to_datetime(retry) - self._utcnow()).total_seconds()
                    )
        self._blocked_until = self._clock() + delay
        self._failure_status = status

    async def _fetch(self) -> TrafficSnapshot:
        status, records, snapshot_id, received_at = await self._request(POSITIONS_URL)
        self._radius = records
        positions = [record.current(self._clock()) for record in records.values()]
        return TrafficSnapshot(
            status=status,
            snapshot_id=snapshot_id,
            aircraft=positions[:MAX_FLIGHTS],
            fetched_at=received_at,
            advisory=advise_traffic(status, positions),
        )

    async def _request(
        self, url: str
    ) -> tuple[TrafficStatus, dict[str, _Record], str | None, datetime | None]:
        if self._clock() < self._blocked_until:
            return self._failure_status, {}, None, None
        wait = self._next_request_at - self._clock()
        if wait > 0:
            await self._sleep(wait)
        self._next_request_at = self._clock() + 1.0
        response = None
        try:
            async with httpx.AsyncClient(
                transport=self._transport, timeout=5, trust_env=False
            ) as client:
                response = await client.get(url, headers={"Accept": "application/json"})
            response.raise_for_status()
            body = response.json()
            if not isinstance(body, dict) or not isinstance(body.get("ac"), list):
                raise ValueError("invalid_provider_payload")
            source_time = provider_timestamp(body.get("now"))
        except (httpx.HTTPError, ValueError, RecursionError):
            status = (
                "rate_limited"
                if response is not None and response.status_code == 429
                else "unavailable"
            )
            self._backoff(status, response)
            return status, {}, None, None
        received_at = self._utcnow().astimezone(UTC)
        received_clock = self._clock()
        snapshot_id = uuid4().hex
        positions = pick_aircraft(
            body["ac"], snapshot_id=snapshot_id, received_at=received_at, provider_time=source_time
        )
        records: dict[str, _Record] = {}
        for position in positions:
            previous = self._sources.get(position.id)
            if previous is not None:
                old = previous.current(received_clock)
                # Repeated/older provider snapshots must not rejuvenate source age.
                same_source = (
                    source_time is not None
                    and old.provider_snapshot_at is not None
                    and source_time <= old.provider_snapshot_at
                )
                # Without a provider timestamp, conservatively retain the time of an
                # unchanged report. A repeated HTTP success is not a new observation.
                unchanged = source_time is None and all(
                    getattr(position, key) == getattr(old, key)
                    for key in ("lat", "lon", "track", "alt", "gspeed", "on_ground")
                )
                if same_source or unchanged:
                    position = position.model_copy(
                        update={
                            "observed_at": min(position.observed_at, old.observed_at),
                            "age_s": max(position.age_s or 0, old.age_s or 0),
                        }
                    )
            record = _Record(position, received_clock)
            records[position.id] = record
            self._sources[position.id] = record
            self._sources.move_to_end(position.id)
        while len(self._sources) > MAX_SOURCE_RECORDS:
            self._sources.popitem(last=False)
        self._snapshots[snapshot_id] = (received_clock, records)
        self._prune()
        return "ok", records, snapshot_id, received_at


def build_traffic_router(service: AdsbTraffic) -> APIRouter:
    router = APIRouter(prefix="/api")

    @router.get("/traffic")
    async def traffic(response: Response) -> TrafficSnapshot:
        response.headers["Cache-Control"] = "no-store"
        return await service.snapshot()

    @router.get("/traffic/aircraft/{aircraft_id}")
    async def selected_aircraft(aircraft_id: str, response: Response) -> AircraftPosition:
        response.headers["Cache-Control"] = "no-store"
        try:
            return await service.selected(aircraft_id)
        except ValueError as exc:
            raise HTTPException(
                status_code=422, detail=str(exc), headers={"Cache-Control": "no-store"}
            ) from exc

    return router
