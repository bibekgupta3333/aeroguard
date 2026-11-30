from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.api.traffic import AdsbTraffic
from backend.app import build_app


def fixture_feed() -> AdsbTraffic:
    def provider(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "now": datetime.now(UTC).timestamp(),
                "ac": [
                    {
                        "hex": "abc123",
                        "lat": 28.49,
                        "lon": -81.35,
                        "track": 15,
                        "alt_baro": 1000,
                        "gs": 95,
                        "flight": "TEST123",
                        "seen_pos": 1,
                    }
                ],
            },
        )

    return AdsbTraffic(transport=httpx.MockTransport(provider))


def fork_payload(position: dict) -> dict:
    return {
        "snapshot_id": position["snapshot_id"],
        "aircraft_id": position["id"],
        "mode": "rules",
        "speed": 1,
        "assumptions": {
            "proxy_accepted": True,
            "battery_pct": 85,
            "altitude_m": 240,
            "speed_mps": 60,
            "destination_site": "site_A",
        },
    }


@pytest.mark.e2e
def test_fork_rest_stream_injection_stop_and_replay(tmp_path: Path) -> None:
    """TC-FORK-API-01 Fresh provider observation starts an independently controlled sim."""
    with TestClient(build_app(runs_dir=tmp_path, traffic=fixture_feed())) as client:
        position = client.get("/api/traffic").json()["aircraft"][0]
        reply = client.post("/api/scenario-forks", json=fork_payload(position))
        assert reply.status_code == 201, reply.text
        record = reply.json()
        initial = record["initialization"]
        assert initial["aircraft_state"]["lat"] == position["lat"]
        assert initial["aircraft_state"]["alt_m"] == 240
        assert initial["observation"]["alt"] == 1000
        assert initial["profile"]["aircraft_type"] == "generic_evtol"
        run_id = record["run_id"]
        control = f"/api/runs/{run_id}/control"
        with client.websocket_connect(f"/ws/run/{run_id}") as socket:
            state = socket.receive_json()
            assert state["type"] == "state" and state["t"] == 0
            assert state["data"]["initialization"] == initial
            assert (
                client.post(
                    control, json={"action": "inject", "event": {"type": "pilot_unresponsive"}}
                ).status_code
                == 200
            )
            assert (
                client.post(
                    control,
                    json={"action": "inject", "event": {"type": "site_ready", "site": "site_B"}},
                ).status_code
                == 200
            )
            assert client.post(control, json={"action": "pause"}).status_code == 200
            assert client.post(control, json={"action": "stop"}).status_code == 200
            while (message := socket.receive_json())["type"] != "run_end":
                pass
            assert message["data"]["outcome"] == "stopped"
            assert message["data"]["benchmark_applicable"] is False
        replay = client.get(f"/api/runs/{run_id}/replay").json()["messages"]
        assert replay[0] == state
        assert replay[-1]["data"]["outcome"] == "stopped"
        assert client.post(control, json={"action": "resume"}).status_code == 409


@pytest.mark.parametrize(
    "change,status",
    [
        ({"snapshot_id": "invented"}, 409),
        ({"aircraft_id": "ffffff"}, 409),
        ({"speed": 32}, 422),
        ({"lat": 29}, 422),
        ({"mode": "llm_lora"}, 422),
    ],
)
def test_fork_rejects_untrusted_or_unsupported_initialization(
    tmp_path: Path,
    change: dict,
    status: int,
) -> None:
    """TC-FORK-API-02 Forged snapshots, client coordinates and unavailable modes fail closed."""
    with TestClient(build_app(runs_dir=tmp_path, traffic=fixture_feed())) as client:
        position = client.get("/api/traffic").json()["aircraft"][0]
        response = client.post("/api/scenario-forks", json=fork_payload(position) | change)
        assert response.status_code == status, response.text
        assert not list(tmp_path.glob("*.jsonl"))


def test_snapshot_expiring_during_construction_never_starts(tmp_path: Path) -> None:
    """TC-FORK-API-03 Recheck source age after awaited construction and discard stale runs."""
    from backend.app import ROOT
    from backend.runner.manager import RunManager
    from backend.runner.scenarios import ScenarioCatalog

    clock = [0.0]
    traffic = AdsbTraffic(
        clock=lambda: clock[0],
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json={
                    "ac": [
                        {
                            "hex": "abc123",
                            "lat": 28.49,
                            "lon": -81.35,
                            "alt_baro": 1000,
                            "gs": 95,
                            "track": 15,
                            "seen_pos": 1,
                        }
                    ]
                },
            )
        ),
    )
    data = ROOT / "data"
    manager = RunManager(ScenarioCatalog(data / "scenarios/scenarios.yaml"), data, tmp_path)
    create = manager.create_fork

    async def delayed(initialization, mode, speed):
        runner = await create(initialization, mode, speed)
        clock[0] = 16
        return runner

    manager.create_fork = delayed
    with TestClient(build_app(manager=manager, traffic=traffic)) as client:
        position = client.get("/api/traffic").json()["aircraft"][0]
        response = client.post("/api/scenario-forks", json=fork_payload(position))
        assert response.status_code == 409
        assert "stale_observation" in response.json()["detail"]
        assert not manager.runs and not manager.tasks
        assert not list(tmp_path.glob("*.jsonl"))
