"""WBS 7.1 observation contracts; HTTP and both clocks are deterministic."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.api.traffic import (
    AdsbTraffic,
    AircraftPosition,
    build_traffic_router,
    pick_aircraft,
)

EPOCH = datetime(2026, 11, 30, tzinfo=UTC)


class Feed:
    def __init__(self, rows: list[dict] | None = None) -> None:
        self.time = 0.0
        self.body = {"now": EPOCH.timestamp(), "ac": rows if rows is not None else [report()]}
        self.status = 200
        self.headers: dict[str, str] = {}
        self.calls: list[tuple[float, str]] = []
        self.waits: list[float] = []
        self.service = AdsbTraffic(
            transport=httpx.MockTransport(self.request),
            clock=lambda: self.time,
            utcnow=lambda: EPOCH + timedelta(seconds=self.time),
            sleep=self.sleep,
        )

    def request(self, request: httpx.Request) -> httpx.Response:
        self.calls.append((self.time, request.url.path))
        return httpx.Response(self.status, json=self.body, headers=self.headers)

    async def sleep(self, seconds: float) -> None:
        self.waits.append(seconds)
        self.time += seconds


def report(**updates: object) -> dict:
    return {
        "hex": "ABC123",
        "lat": 28.51,
        "lon": -81.3,
        "seen_pos": 2.0,
        "alt_baro": 4000,
        "gs": 120,
        "track": 45,
        "t": "C172",
        **updates,
    }


def test_source_time_cache_age_and_units() -> None:
    """TC-OBS-01: source offset and cache elapsed time both count toward freshness."""

    async def run() -> None:
        feed = Feed()
        feed.body["now"] = (EPOCH - timedelta(seconds=3)).timestamp()
        first = await feed.service.snapshot()
        aircraft = first.aircraft[0]
        assert aircraft.id == "abc123"
        assert aircraft.observed_at == EPOCH - timedelta(seconds=5)
        assert aircraft.received_at == EPOCH
        assert aircraft.age_s == 5
        assert aircraft.provider == "adsb.fi"
        assert aircraft.alt == 4000 and aircraft.alt_unit == "ft"
        assert aircraft.gspeed == 120 and aircraft.gspeed_unit == "knots"
        assert aircraft.track_unit == "degrees_true"
        assert aircraft.aircraft_type == "C172"
        assert aircraft.altitude_reference == "barometric"
        assert aircraft.on_ground is False
        assert aircraft.time_assumption is None
        feed.time = 7
        cached = await feed.service.snapshot()
        assert cached.snapshot_id == first.snapshot_id == aircraft.snapshot_id
        assert cached.aircraft[0].age_s == 12
        assert first.aircraft[0].age_s == 5
        assert len(feed.calls) == 1
        resolved = await feed.service.observation(aircraft.snapshot_id, "ABC123")
        assert resolved.age_s == 12
        feed.time = 10
        assert (await feed.service.observation(aircraft.snapshot_id, "abc123")).age_s == 15
        feed.time = 10.01
        with pytest.raises(ValueError, match="stale_observation"):
            await feed.service.observation(aircraft.snapshot_id, "abc123")
        assert len(feed.calls) == 1

    asyncio.run(run())


@pytest.mark.parametrize("milliseconds", [False, True])
def test_provider_snapshot_duplicates_never_reset_age(milliseconds: bool) -> None:
    """TC-OBS-02: repeated provider timestamps remain stale after a successful HTTP fetch."""

    async def run() -> None:
        feed = Feed()
        if milliseconds:
            feed.body["now"] *= 1000
        first = await feed.service.snapshot()
        feed.time = 10
        # Even a bogus younger seen_pos cannot rejuvenate the same source snapshot.
        feed.body["ac"] = [report(seen_pos=0)]
        second = await feed.service.snapshot()
        assert first.snapshot_id != second.snapshot_id
        assert second.aircraft[0].observed_at == first.aircraft[0].observed_at
        assert second.aircraft[0].age_s == 12
        feed.time = 14
        with pytest.raises(ValueError, match="stale_observation"):
            await feed.service.observation(second.snapshot_id, "abc123")
        assert len(feed.calls) == 2

    asyncio.run(run())


def test_missing_provider_time_is_explicit_and_duplicates_are_conservative() -> None:
    """TC-OBS-03: missing source time uses a labeled receive-time assumption once."""

    async def run() -> None:
        feed = Feed()
        del feed.body["now"]
        first = (await feed.service.snapshot()).aircraft[0]
        assert first.time_assumption == "received_at_minus_seen_pos"
        assert first.provider_snapshot_at is None
        assert first.observed_at == EPOCH - timedelta(seconds=2)
        feed.time = 10
        second = (await feed.service.snapshot()).aircraft[0]
        assert second.observed_at == first.observed_at
        assert second.age_s == 12
        feed.time = 20
        feed.body["ac"] = [report(lat=28.52)]
        third = (await feed.service.snapshot()).aircraft[0]
        assert third.age_s == 2
        assert third.observed_at == EPOCH + timedelta(seconds=18)

    asyncio.run(run())


def test_new_snapshot_with_unchanged_position_time_is_not_fresh() -> None:
    """TC-OBS-04: advancing snapshot time with increasing seen_pos preserves source age."""

    async def run() -> None:
        feed = Feed()
        await feed.service.snapshot()
        feed.time = 20
        feed.body["now"] += 20
        feed.body["ac"] = [report(seen_pos=22)]
        snapshot = await feed.service.snapshot()
        assert snapshot.aircraft[0].age_s == 22
        with pytest.raises(ValueError, match="stale_observation"):
            await feed.service.selected("abc123")

    asyncio.run(run())


@pytest.mark.parametrize(
    ("altitude", "ground", "reference"),
    [("ground", True, "unknown"), (None, None, "unknown"), (0, False, "barometric")],
)
def test_unknown_and_ground_are_distinct(
    altitude: object, ground: bool | None, reference: str
) -> None:
    """TC-OBS-05: ground, unknown and zero barometric altitude remain distinguishable."""
    position = pick_aircraft([report(alt_baro=altitude)])[0]
    assert position.on_ground is ground
    assert position.altitude_reference == reference
    assert position.alt == (0 if altitude == 0 else None)


@pytest.mark.parametrize(
    "updates",
    [
        {"hex": "bad"},
        {"hex": " abc123"},
        {"hex": "abcdefg"},
        {"hex": "abc/12"},
        {"lat": float("nan")},
        {"lon": float("inf")},
        {"track": float("inf")},
        {"alt_baro": float("nan")},
        {"gs": float("inf")},
        {"seen_pos": float("nan")},
        {"seen_pos": -1},
        {"lat": 91},
    ],
)
def test_malformed_reports_are_rejected(updates: dict) -> None:
    """TC-OBS-06: invalid identity, bounds and nonfinite fields never enter the cache."""
    assert pick_aircraft([report(**updates)]) == []


def test_normalized_duplicates_and_non_icao_ids() -> None:
    """TC-OBS-07: normalize case, collapse duplicate identity and retain non-ICAO flags."""
    positions = pick_aircraft([report(), report(hex="abc123"), report(hex="~DEF456")])
    assert [p.id for p in positions] == ["abc123", "~def456"]


def test_unknown_snapshot_id_pair_and_expiry() -> None:
    """TC-OBS-08: resolve only a known snapshot/aircraft pair inside bounded retention."""

    async def run() -> None:
        feed = Feed()
        first = await feed.service.snapshot()
        with pytest.raises(ValueError, match="unknown_snapshot"):
            await feed.service.observation("invented", "abc123")
        with pytest.raises(ValueError, match="unknown_aircraft"):
            await feed.service.observation(first.snapshot_id, "def456")
        with pytest.raises(ValueError, match="invalid_aircraft_id"):
            await feed.service.observation(first.snapshot_id, "not-an-id")
        feed.time = 16
        with pytest.raises(ValueError, match="stale_observation"):
            await feed.service.observation(first.snapshot_id, "abc123")
        feed.time = 121
        with pytest.raises(ValueError, match="unknown_snapshot"):
            await feed.service.observation(first.snapshot_id, "abc123")

    asyncio.run(run())


def test_snapshot_count_bound(monkeypatch: pytest.MonkeyPatch) -> None:
    """TC-OBS-09: the record count bound evicts the oldest snapshot before its TTL."""
    monkeypatch.setattr("backend.api.traffic.MAX_SNAPSHOTS", 2)

    async def run() -> None:
        feed = Feed()
        first = await feed.service.snapshot()
        feed.time = 10
        await feed.service.snapshot()
        feed.time = 20
        await feed.service.snapshot()
        with pytest.raises(ValueError, match="unknown_snapshot"):
            await feed.service.observation(first.snapshot_id, "abc123")

    asyncio.run(run())


def test_selected_lookup_and_observation_survive_display_cap() -> None:
    """TC-OBS-10: all radius reports remain selectable beyond the nearest 20 markers."""

    async def run() -> None:
        feed = Feed([report(hex=f"{i:06x}", lat=28.51 + i / 1000) for i in range(25)])
        snapshot = await feed.service.snapshot()
        assert len(snapshot.aircraft) == 20
        selected = await feed.service.selected("000018")
        assert selected.id == "000018"
        assert selected.snapshot_id == snapshot.snapshot_id
        assert await feed.service.observation(snapshot.snapshot_id, "000018") == selected
        assert len(feed.calls) == 1
        feed.time = 10
        feed.body["now"] += 10
        feed.body["ac"] = [report(hex="000018", lat=28.9)]
        await feed.service.snapshot()
        assert (await feed.service.selected("000018")).lat == 28.9
        assert (
            await feed.service.observation(snapshot.snapshot_id, "000018")
        ).lat == pytest.approx(28.534)

    asyncio.run(run())


def test_selected_id_request_uses_shared_lock_spacing_and_cache() -> None:
    """TC-OBS-11: selected-ID requests serialize with radius requests and are reused."""

    async def run() -> None:
        feed = Feed([])
        await feed.service.snapshot()
        feed.body["ac"] = [report()]
        first, second = await asyncio.gather(
            feed.service.selected("ABC123"), feed.service.selected("abc123")
        )
        assert first == second
        assert len(feed.calls) == 2
        assert feed.calls[1] == (1.0, "/api/v2/hex/abc123")
        assert feed.waits == [1.0]
        assert await feed.service.observation(first.snapshot_id, "abc123") == first
        feed.body["ac"] = [report(hex="def456")]
        await feed.service.selected("def456")
        assert feed.calls[-1][0] == 2.0

    asyncio.run(run())


@pytest.mark.parametrize("date_header", [False, True])
def test_retry_after_blocks_both_request_types(date_header: bool) -> None:
    """TC-OBS-12: Retry-After overrides the 60-second shared provider failure backoff."""

    async def run() -> None:
        feed = Feed([])
        await feed.service.snapshot()
        feed.status = 429
        feed.headers = {
            "Retry-After": (
                format_datetime(EPOCH + timedelta(seconds=121), usegmt=True)
                if date_header
                else "120"
            )
        }
        with pytest.raises(ValueError, match="provider_rate_limited"):
            await feed.service.selected("abc123")
        assert feed.time == 1
        feed.time = 70
        assert (await feed.service.snapshot()).status == "rate_limited"
        with pytest.raises(ValueError, match="provider_rate_limited"):
            await feed.service.selected("def456")
        assert len(feed.calls) == 2
        feed.status = 200
        feed.time = 121
        feed.body["now"] = (EPOCH + timedelta(seconds=121)).timestamp()
        feed.body["ac"] = [report()]
        assert (await feed.service.snapshot()).status == "ok"
        assert len(feed.calls) == 3

    asyncio.run(run())


@pytest.mark.parametrize("status", [429, 500])
def test_failure_default_backoff(status: int) -> None:
    """TC-OBS-13: failures without Retry-After suppress all requests for 60 seconds."""

    async def run() -> None:
        feed = Feed()
        feed.status = status
        await feed.service.snapshot()
        feed.time = 59
        with pytest.raises(ValueError, match="provider_"):
            await feed.service.selected("abc123")
        assert len(feed.calls) == 1
        feed.time = 60
        await feed.service.snapshot()
        assert len(feed.calls) == 2

    asyncio.run(run())


def test_selected_unknown_and_invalid_id_do_not_repeat_requests() -> None:
    """TC-OBS-14: malformed IDs never reach upstream; unknown IDs use a bounded cache."""

    async def run() -> None:
        feed = Feed([])
        with pytest.raises(ValueError, match="invalid_aircraft_id"):
            await feed.service.selected("bad")
        assert not feed.calls
        for _ in range(2):
            with pytest.raises(ValueError, match="unknown_aircraft"):
                await feed.service.selected("abc123")
        assert len(feed.calls) == 2

    asyncio.run(run())


@pytest.mark.parametrize("timestamp", ["bad", True, 1e300])
def test_invalid_provider_timestamp_fails_closed(timestamp: object) -> None:
    """TC-OBS-15: corrupt provider timestamps cannot silently assume current freshness."""

    async def run() -> None:
        feed = Feed()
        feed.body["now"] = timestamp
        assert (await feed.service.snapshot()).status == "unavailable"

    asyncio.run(run())


def test_selected_route_and_stale_reason() -> None:
    """TC-OBS-16: HTTP selection exposes metadata and a readable stale rejection."""
    feed = Feed()
    app = FastAPI()
    app.include_router(build_traffic_router(feed.service))
    with TestClient(app) as client:
        response = client.get("/api/traffic/aircraft/ABC123")
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        assert response.json()["age_s"] == 2
        assert response.json()["observed_at"].endswith("Z")
        feed.time = 16
        response = client.get("/api/traffic/aircraft/abc123")
        assert response.status_code == 422
        assert "stale_observation" in response.json()["detail"]
        assert response.headers["cache-control"] == "no-store"


def test_observation_model_rejects_naive_time_and_is_immutable() -> None:
    """TC-OBS-17: observation value objects require aware timestamps and resist mutation."""
    position = pick_aircraft([report()])[0]
    with pytest.raises(ValidationError):
        AircraftPosition.model_validate(
            {**position.model_dump(), "observed_at": datetime(2026, 1, 1)}
        )
    with pytest.raises(ValidationError):
        position.lat = 0


def test_older_snapshot_and_old_source_report_cannot_gain_freshness() -> None:
    """TC-OBS-18: out-of-order snapshots preserve the oldest known source time."""

    async def run() -> None:
        feed = Feed()
        await feed.service.snapshot()
        feed.time = 10
        feed.body["now"] -= 5
        feed.body["ac"] = [report(seen_pos=8)]
        snapshot = await feed.service.snapshot()
        aircraft = snapshot.aircraft[0]
        assert aircraft.observed_at == EPOCH - timedelta(seconds=13)
        assert aircraft.age_s == 23
        with pytest.raises(ValueError, match="stale_observation"):
            await feed.service.observation(snapshot.snapshot_id, "abc123")

    asyncio.run(run())


def test_selected_disappearing_from_radius_is_refetched_by_id() -> None:
    """TC-OBS-19: a selected track leaving the feed is fetched under the same limiter."""

    async def run() -> None:
        feed = Feed()
        snapshot = await feed.service.snapshot()
        feed.time = 10
        feed.body["now"] += 10
        feed.body["ac"] = []
        await feed.service.snapshot()
        feed.body["ac"] = [report(lat=29.5)]
        selected = await feed.service.selected("ABC123")
        assert selected.lat == 29.5
        assert selected.snapshot_id != snapshot.snapshot_id
        assert feed.calls[-1] == (11.0, "/api/v2/hex/abc123")
        assert (await feed.service.observation(snapshot.snapshot_id, "abc123")).lat == 28.51

    asyncio.run(run())


@pytest.mark.parametrize("header", ["invalid-date", "NaN", "0", "-100"])
def test_invalid_retry_after_keeps_minimum_backoff(header: str) -> None:
    """TC-OBS-20: malformed or short retry instructions cannot bypass failure backoff."""

    async def run() -> None:
        feed = Feed()
        feed.status = 503
        feed.headers = {"Retry-After": header}
        await feed.service.snapshot()
        feed.time = 59
        await feed.service.snapshot()
        assert len(feed.calls) == 1
        feed.time = 60
        await feed.service.snapshot()
        assert len(feed.calls) == 2

    asyncio.run(run())


@pytest.mark.parametrize("seen_pos", [2, 40])
def test_future_source_time_is_rejected(seen_pos: float) -> None:
    """TC-OBS-21: a future-derived observation never enters the selectable cache."""

    async def run() -> None:
        feed = Feed()
        feed.body["now"] += 30
        feed.body["ac"] = [report(seen_pos=seen_pos)]
        snapshot = await feed.service.snapshot()
        assert snapshot.aircraft == []
        with pytest.raises(ValueError, match="unknown_aircraft"):
            await feed.service.observation(snapshot.snapshot_id, "abc123")

    asyncio.run(run())


def test_selected_response_must_match_requested_identity() -> None:
    """TC-OBS-22: an unrelated provider ID never resolves as the requested aircraft."""

    async def run() -> None:
        feed = Feed([])
        await feed.service.snapshot()
        feed.body["ac"] = [report(hex="DEF456")]
        with pytest.raises(ValueError, match="unknown_aircraft"):
            await feed.service.selected("ABC123")
        assert feed.calls[-1][1] == "/api/v2/hex/abc123"
        assert len(feed.calls) == 2
        # Negative caching also cannot substitute an unrelated valid report.
        with pytest.raises(ValueError, match="unknown_aircraft"):
            await feed.service.selected("abc123")
        assert len(feed.calls) == 2

    asyncio.run(run())


def test_snapshot_cannot_resolve_aircraft_from_another_snapshot() -> None:
    """TC-OBS-23: two known IDs remain bound to their own server-issued snapshots."""

    async def run() -> None:
        feed = Feed()
        first = await feed.service.snapshot()
        feed.time = 10
        feed.body["now"] += 10
        feed.body["ac"] = [report(hex="DEF456")]
        second = await feed.service.snapshot()
        assert (await feed.service.observation(first.snapshot_id, "ABC123")).id == "abc123"
        assert (await feed.service.observation(second.snapshot_id, "DEF456")).id == "def456"
        with pytest.raises(ValueError, match="unknown_aircraft"):
            await feed.service.observation(first.snapshot_id, "DEF456")
        with pytest.raises(ValueError, match="unknown_aircraft"):
            await feed.service.observation(second.snapshot_id, "ABC123")

    asyncio.run(run())
