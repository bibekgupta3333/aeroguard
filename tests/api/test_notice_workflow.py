from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.api.traffic import AdsbTraffic
from backend.app import build_app
from backend.decision.notices import NoticeInterpreter


def make_app(tmp_path: Path):
    feed = AdsbTraffic(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json={
                    "ac": [
                        {
                            "hex": "abc123",
                            "lat": 28.49,
                            "lon": -81.35,
                            "seen_pos": 0,
                            "track": 15,
                            "alt_baro": 1000,
                            "gs": 95,
                        }
                    ],
                },
            )
        )
    )

    def model(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        context = json.loads(body["messages"][1]["content"])
        now = datetime.fromisoformat(context["scenario_utc"])
        return httpx.Response(
            200,
            json={
                "message": {
                    "content": json.dumps(
                        {
                            "facts": [
                                {
                                    "site_id": "site_B",
                                    "capability": "landing",
                                    "status": "ready",
                                    "source_span": "site_B landing ready",
                                    "effective_at_utc": now.isoformat(),
                                    "expires_at_utc": (now + timedelta(seconds=300)).isoformat(),
                                }
                            ],
                            "clarification": None,
                        }
                    )
                }
            },
        )

    return build_app(
        runs_dir=tmp_path,
        traffic=feed,
        notice_interpreter=NoticeInterpreter(transport=httpx.MockTransport(model)),
    )


def start_fork(client: TestClient) -> str:
    observation = client.get("/api/traffic").json()["aircraft"][0]
    response = client.post(
        "/api/scenario-forks",
        json={
            "snapshot_id": observation["snapshot_id"],
            "aircraft_id": observation["id"],
            "mode": "rules",
            "assumptions": {"proxy_accepted": True, "battery_pct": 85},
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["run_id"]


def preview(client: TestClient, run_id: str) -> dict:
    response = client.post(
        f"/api/runs/{run_id}/notices/preview",
        json={
            "text": "site_B landing ready",
            "source": "simulation operator fixture",
            "reported_at_utc": datetime.now(UTC).isoformat(),
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.e2e
def test_interpretation_has_no_authority_before_confirmation(tmp_path: Path) -> None:
    """TC-NOTICE-API-01 Model preview cannot set readiness until explicit operator confirmation."""
    with TestClient(make_app(tmp_path)) as client:
        run_id = start_fork(client)
        client.post(f"/api/runs/{run_id}/control", json={"action": "pause"})
        proposal = preview(client, run_id)
        facts = proposal["interpretation"]["facts"]
        assert proposal["requires_confirmation"] and facts[0]["status"] == "ready"
        journal = client.get(f"/api/runs/{run_id}/replay").json()["messages"]
        states = [m["data"] for m in journal if m["type"] == "state"]
        assert states[-1]["site_statuses"]["site_B"] == "unknown"
        path = f"/api/runs/{run_id}/notices/{proposal['preview_id']}/confirm"
        assert client.post(path, json={"confirmed": False, "facts": facts}).status_code == 422
        accepted = client.post(path, json={"confirmed": True, "facts": facts})
        assert accepted.status_code == 200, accepted.text
        assert accepted.json()["applied"][0]["source"] == "operator_confirmed_synthetic_notice"
        assert client.post(path, json={"confirmed": True, "facts": facts}).status_code == 422
        assert (
            client.post(f"/api/runs/{run_id}/control", json={"action": "stop"}).status_code == 200
        )


@pytest.mark.parametrize(
    "mutation", ["site", "span", "expiry", "missing_time", "number_confirmation"]
)
def test_confirmation_rejects_unsupported_edits(tmp_path: Path, mutation: str) -> None:
    """TC-NOTICE-API-02 Reject forged sites, unsupported evidence, bad dates and truthy consent."""
    with TestClient(make_app(tmp_path)) as client:
        run_id = start_fork(client)
        proposed = preview(client, run_id)
        fact = proposed["interpretation"]["facts"][0]
        if mutation == "site":
            fact["site_id"] = "site_Z"
        elif mutation == "span":
            fact["source_span"] = "invented evidence"
        elif mutation == "expiry":
            fact["expires_at_utc"] = "2000-01-01T00:00:00Z"
        elif mutation == "missing_time":
            fact["expires_at_utc"] = None
        confirmation = 1 if mutation == "number_confirmation" else True
        reply = client.post(
            f"/api/runs/{run_id}/notices/{proposed['preview_id']}/confirm",
            json={"confirmed": confirmation, "facts": [fact]},
        )
        assert reply.status_code == 422, reply.text
        journal = client.get(f"/api/runs/{run_id}/replay").json()["messages"]
        assert not any(
            m["type"] == "event" and m["data"]["type"] == "notice_confirmed" for m in journal
        )


def test_other_session_cannot_read_mutate_or_stream_run(tmp_path: Path) -> None:
    """TC-SESSION-API-01 Session ownership protects run data, control, notice preview and WebSocket."""
    from starlette.websockets import WebSocketDisconnect

    app = make_app(tmp_path)
    with TestClient(app) as owner:
        run_id = start_fork(owner)
        cookie = owner.cookies.get("aeroguard_session")
        assert cookie
        owner.cookies.clear()
        for path in (f"/api/runs/{run_id}", f"/api/runs/{run_id}/replay"):
            assert owner.get(path).status_code == 404
        assert owner.post(f"/api/runs/{run_id}/control", json={"action": "stop"}).status_code == 404
        assert (
            owner.post(
                f"/api/runs/{run_id}/notices/preview",
                json={
                    "text": "site_B ready",
                    "source": "fixture",
                    "reported_at_utc": datetime.now(UTC).isoformat(),
                },
            ).status_code
            == 404
        )
        with pytest.raises(WebSocketDisconnect), owner.websocket_connect(f"/ws/run/{run_id}"):
            pass
        owner.cookies.set("aeroguard_session", cookie)
        assert owner.get(f"/api/runs/{run_id}").status_code == 200
        assert owner.post(f"/api/runs/{run_id}/control", json={"action": "stop"}).status_code == 200


def test_manual_closure_can_supersede_confirmed_notice(tmp_path: Path) -> None:
    """TC-NOTICE-API-03 A later operator closure overrides an earlier confirmed readiness notice."""
    with TestClient(make_app(tmp_path)) as client:
        run_id = start_fork(client)
        control = f"/api/runs/{run_id}/control"
        client.post(control, json={"action": "pause"})
        proposed = preview(client, run_id)
        response = client.post(
            f"/api/runs/{run_id}/notices/{proposed['preview_id']}/confirm",
            json={
                "confirmed": True,
                "facts": proposed["interpretation"]["facts"],
            },
        )
        assert response.status_code == 200
        assert (
            client.post(
                control,
                json={"action": "inject", "event": {"type": "site_closed", "site": "site_B"}},
            ).status_code
            == 200
        )
        client.post(control, json={"action": "resume"})
        with client.websocket_connect(f"/ws/run/{run_id}") as socket:
            while True:
                message = socket.receive_json()
                if message["type"] == "state" and message["t"] >= 0.2:
                    assert message["data"]["site_statuses"]["site_B"] == "closed"
                    break
        client.post(control, json={"action": "stop"})


def test_run_admission_limits_are_shared_and_release_on_stop(tmp_path: Path) -> None:
    """TC-SESSION-API-02 Bound concurrent runs before construction and release slots on completion."""
    from backend.api.sessions import RunAccessRegistry
    from backend.app import ROOT
    from backend.runner.manager import RunManager
    from backend.runner.scenarios import ScenarioCatalog

    data = ROOT / "data"
    manager = RunManager(ScenarioCatalog(data / "scenarios/scenarios.yaml"), data, tmp_path)
    access = RunAccessRegistry(max_global_active=2, max_session_active=2)
    with TestClient(build_app(manager=manager, access=access)) as client:
        body = {"scenario_id": next(iter(manager.catalog.scenarios)), "mode": "rules"}
        first = client.post("/api/runs", json=body)
        second = client.post("/api/runs", json=body)
        assert first.status_code == second.status_code == 201
        assert client.post("/api/runs", json=body).status_code == 429
        assert len(manager.runs) == 2
        run_id = first.json()["run_id"]
        client.post(f"/api/runs/{run_id}/control", json={"action": "stop"})
        with client.websocket_connect(f"/ws/run/{run_id}") as socket:
            while socket.receive_json()["type"] != "run_end":
                pass
        assert client.post("/api/runs", json=body).status_code == 201


def test_failed_creation_does_not_exhaust_cookie_sessions(tmp_path: Path) -> None:
    """TC-SESSION-API-03 Failed admissions reclaim unreturned session cookies and preserve capacity."""
    from backend.api.sessions import RunAccessRegistry
    from backend.app import ROOT
    from backend.runner.manager import RunManager
    from backend.runner.scenarios import ScenarioCatalog

    data = ROOT / "data"

    def unavailable(_: str):
        raise OSError("fixture unavailable")

    manager = RunManager(
        ScenarioCatalog(data / "scenarios/scenarios.yaml"), data, tmp_path, unavailable
    )
    access = RunAccessRegistry(max_sessions=2)
    with TestClient(build_app(manager=manager, access=access)) as client:
        body = {"scenario_id": next(iter(manager.catalog.scenarios)), "mode": "llm"}
        for _ in range(6):
            response = client.post("/api/runs", json=body)
            assert response.status_code == 503
            assert "Decision service unavailable" in response.json()["detail"]
        assert not access._sessions


def test_eviction_does_not_make_owned_fixed_scenario_public(tmp_path: Path) -> None:
    """TC-SESSION-API-04 Persist privacy scope so eviction and restart never make runs public."""
    from backend.app import ROOT
    from backend.runner.manager import RunManager
    from backend.runner.scenarios import ScenarioCatalog

    data = ROOT / "data"
    manager = RunManager(ScenarioCatalog(data / "scenarios/scenarios.yaml"), data, tmp_path)
    with TestClient(build_app(manager=manager)) as client:
        response = client.post(
            "/api/runs",
            json={"scenario_id": next(iter(manager.catalog.scenarios)), "mode": "rules"},
        )
        run_id = response.json()["run_id"]
        client.post(f"/api/runs/{run_id}/control", json={"action": "stop"})
        with client.websocket_connect(f"/ws/run/{run_id}") as socket:
            while socket.receive_json()["type"] != "run_end":
                pass
        manager.runs.pop(run_id)
        assert client.get(f"/api/runs/{run_id}").status_code == 200
        client.cookies.clear()
        assert client.get(f"/api/runs/{run_id}").status_code == 404
        assert client.get(f"/api/runs/{run_id}/replay").status_code == 404
    with TestClient(
        build_app(runs_dir=tmp_path, public_legacy_run_ids=frozenset({run_id}))
    ) as restarted:
        assert restarted.get(f"/api/runs/{run_id}").status_code == 404
