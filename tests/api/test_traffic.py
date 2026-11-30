from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.api.traffic import AdsbTraffic
from backend.app import build_app


def test_traffic_calls_adsb_fi_without_credentials_and_reuses_snapshot(tmp_path: Path) -> None:
    """TC-API-06: query the Orlando radius without credentials and share the result."""
    clock = 0.0
    calls = 0

    def positions(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        assert request.url.host == "opendata.adsb.fi"
        assert request.url.path == "/api/v3/lat/28.51/lon/-81.3/dist/35"
        assert "Authorization" not in request.headers
        assert "x-api-key" not in request.headers
        flight = {
            "hex": "abc123",
            "lat": 28.5,
            "lon": -81.3,
            "track": 45,
            "alt_baro": 4000,
            "gs": 190.4,
            "flight": "TEST01  ",
            "seen_pos": 1.2,
            "extra": "discard this",
        }
        return httpx.Response(
            200,
            json={
                "ac": [
                    flight,
                    flight,
                    {**flight, "hex": "abc124", "alt_baro": "ground"},
                    {**flight, "hex": "abc125", "seen_pos": 61},
                    {**flight, "hex": "abc126", "lat": 100},
                    {"hex": "abc127", "lat": 28.5, "lon": -81.3},
                ]
            },
        )

    traffic = AdsbTraffic(transport=httpx.MockTransport(positions), clock=lambda: clock)
    with TestClient(build_app(traffic=traffic, runs_dir=tmp_path)) as client:
        first = client.get("/api/traffic")
        assert first.status_code == 200
        assert first.headers["Cache-Control"] == "no-store"
        data = first.json()
        assert data["status"] == "ok"
        assert data["refresh_seconds"] == 10
        assert data["advisory"]["decision"] == "review_nearby"
        assert data["advisory"]["nearby_count"] == 2
        assert data["advisory"]["nearest_id"] == "abc123"
        legacy_fields = {"id", "lat", "lon", "track", "alt", "gspeed", "callsign"}
        assert [
            {key: value for key, value in row.items() if key in legacy_fields}
            for row in data["aircraft"]
        ] == [
            {
                "id": "abc123",
                "lat": 28.5,
                "lon": -81.3,
                "track": 45,
                "alt": 4000,
                "gspeed": 190.4,
                "callsign": "TEST01",
            },
            {
                "id": "abc124",
                "lat": 28.5,
                "lon": -81.3,
                "track": 45,
                "alt": None,
                "gspeed": 190.4,
                "callsign": "TEST01",
            },
        ]
        clock = 9
        cached = client.get("/api/traffic").json()
        assert cached["fetched_at"] == data["fetched_at"]
        assert cached["snapshot_id"] == data["snapshot_id"]
        assert [row["age_s"] for row in cached["aircraft"]] == [10.2, 10.2]
        assert cached["aircraft"][0]["observed_at"] == data["aircraft"][0]["observed_at"]
        assert cached["aircraft"][0]["alt_unit"] == "ft"
        assert cached["aircraft"][1]["on_ground"] is True
        assert calls == 1
        clock = 10
        assert client.get("/api/traffic").json()["status"] == "ok"
        assert calls == 2


@pytest.mark.parametrize(
    ("payload", "status"), [({"ac": []}, "ok"), ({"unexpected": []}, "unavailable")]
)
def test_traffic_empty_and_unexpected_responses(tmp_path: Path, payload: dict, status: str) -> None:
    """TC-API-05: distinguish an empty adsb.fi snapshot from a broken provider response."""
    traffic = AdsbTraffic(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=payload))
    )
    with TestClient(build_app(traffic=traffic, runs_dir=tmp_path)) as client:
        result = client.get("/api/traffic").json()
    assert result["status"] == status
    assert result["aircraft"] == []
    expected = "no_recent_reports" if status == "ok" else "feed_unavailable"
    assert result["advisory"]["decision"] == expected


@pytest.mark.parametrize(("http_status", "status"), [(429, "rate_limited"), (500, "unavailable")])
def test_traffic_failure_removes_positions_and_backs_off(
    tmp_path: Path, http_status: int, status: str
) -> None:
    """TC-API-07: reuse errors briefly and avoid showing stale traffic as current."""
    clock = 0.0
    calls = 0

    def request(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(
                200, json={"ac": [{"hex": "abc123", "lat": 28.5, "lon": -81.3, "seen_pos": 2}]}
            )
        return httpx.Response(http_status, json={"upstream": "never forwarded"})

    traffic = AdsbTraffic(transport=httpx.MockTransport(request), clock=lambda: clock)
    with TestClient(build_app(traffic=traffic, runs_dir=tmp_path)) as client:
        assert len(client.get("/api/traffic").json()["aircraft"]) == 1
        clock = 10
        response = client.get("/api/traffic")
        assert response.json()["status"] == status
        assert response.json()["aircraft"] == []
        assert response.json()["advisory"]["decision"] == "feed_unavailable"
        assert "never forwarded" not in response.text
        clock = 69
        assert client.get("/api/traffic").json()["status"] == status
        assert calls == 2


def test_live_advisory_uses_observations_beyond_marker_limit(tmp_path: Path) -> None:
    """TC-API-08: classify the live snapshot and retain the closest marker."""
    distant = {"lon": -81.3, "lat": 28.76, "seen_pos": 2}
    close = {**distant, "lon": -81.31, "lat": 28.51}
    snapshot = [{"hex": f"{i:06x}", **distant} for i in range(20)]
    clock = 0.0

    def positions(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ac": snapshot})

    traffic = AdsbTraffic(transport=httpx.MockTransport(positions), clock=lambda: clock)
    with TestClient(build_app(traffic=traffic, runs_dir=tmp_path)) as client:
        initial = client.get("/api/traffic").json()
        assert initial["advisory"]["decision"] == "monitor_area"

        snapshot.extend({"hex": f"{i:06x}", **close} for i in range(20, 42))
        clock = 10
        updated = client.get("/api/traffic").json()
    assert updated["advisory"]["decision"] == "review_nearby"
    assert updated["advisory"]["nearby_count"] == 22
    assert updated["advisory"]["nearest_id"] == "000014"
    assert updated["advisory"]["nearest_distance_nm"] == pytest.approx(0.53, abs=0.01)
    assert len(updated["aircraft"]) == 20
    assert updated["aircraft"][0]["id"] == "000014"
