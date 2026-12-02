from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from backend.app import build_app


def test_rest_websocket_and_replay(tmp_path: Path) -> None:
    """TC-API-01: a live run streams state and supports control/replay."""
    with TestClient(build_app(runs_dir=tmp_path)) as client:
        catalogue = client.get("/api/scenarios").json()
        scenario_id = catalogue["scenarios"][0]["id"]
        response = client.post("/api/runs", json={"scenario_id": scenario_id, "speed": 32})
        assert response.status_code == 201
        run_id = response.json()["run_id"]
        with client.websocket_connect(f"/ws/run/{run_id}") as socket:
            initial = socket.receive_json()
            assert initial["type"] == "state"
            assert initial["t"] == 0
            assert initial["data"]["phase"] == "cruise"
            control = f"/api/runs/{run_id}/control"
            assert client.post(control, json={"action": "pause"}).status_code == 200
            assert client.post(control, json={"action": "inject"}).status_code == 422
            assert client.post(control, json={"action": "resume"}).status_code == 200
            assert socket.receive_json()["type"] == "state"
        assert client.get(f"/api/runs/{run_id}/replay").json()["messages"][0] == initial
        assert client.get("/api/runs/missing").status_code == 404


def test_eval_and_input_validation(tmp_path: Path) -> None:
    """TC-API-02: evaluate rules and reject unknown scenarios and invalid injections."""
    with TestClient(build_app(runs_dir=tmp_path)) as client:
        assert client.post("/api/runs", json={"scenario_id": "missing"}).status_code == 404
        response = client.post("/api/eval", json={"modes": ["rules"]})
        assert response.status_code == 200
        assert response.json()["metrics"]["rules"]["safe_landings"] == 4
        assert response.json()["metrics"]["rules"]["correct_decision_rate"] == 1
        first = response.json()["results"][0]
        assert (tmp_path / (first["run_id"] + ".jsonl")).is_file()
    with TestClient(build_app(runs_dir=tmp_path)) as restarted:
        # Ownership is deliberately not inferred from a UUID after restart.
        assert restarted.get(f'/api/runs/{first["run_id"]}').status_code == 404


def test_eval_counts_failed_attempts(tmp_path: Path) -> None:
    """TC-API-03: failed attempts remain in the outcome denominator."""
    from backend.app import ROOT
    from backend.decision.service import DecisionService, build_decision_service
    from backend.runner.manager import RunManager
    from backend.runner.scenarios import ScenarioCatalog

    data = ROOT / "data"

    def decisions(mode: str) -> DecisionService:
        if mode == "llm":
            raise OSError("Unavailable fixture")
        return build_decision_service("rules")

    manager = RunManager(
        ScenarioCatalog(data / "scenarios/scenarios.yaml"), data, tmp_path, decisions
    )
    with TestClient(build_app(manager=manager)) as client:
        result = client.post("/api/eval", json={"modes": ["rules", "llm"]}).json()
    assert result["metrics"]["rules"]["correct_decision_rate"] == 1
    assert result["metrics"]["llm"]["total_runs"] == 5
    assert result["metrics"]["llm"]["completed_runs"] == 0
    assert result["metrics"]["llm"]["errored_runs"] == 5
    assert result["metrics"]["llm"]["correct_decision_rate"] == 0


def test_replay_hides_legacy_proposal_and_restores_validation(tmp_path: Path) -> None:
    """TC-API-04: legacy journal proposals cannot expose unchecked text or IDs."""
    import json

    run_id = "a" * 32
    legacy = {"type": "proposal", "t": 0, "data": {"plan_id": "invented", "rationale": "unsafe"}}
    validation = {
        "type": "validation",
        "t": 0,
        "data": {"accepted": False, "reason": "unknown_plan"},
    }
    (tmp_path / f"{run_id}.jsonl").write_text(
        "\n".join(json.dumps(row) for row in (legacy, validation)) + "\n", encoding="utf-8"
    )
    with TestClient(
        build_app(runs_dir=tmp_path, public_legacy_run_ids=frozenset({run_id}))
    ) as client:
        reply = client.get(f"/api/runs/{run_id}/replay")
    assert reply.status_code == 200
    assert reply.json() == {"messages": [validation]}


def test_openrouter_readiness_and_manager_config(monkeypatch, tmp_path: Path) -> None:
    """TC-API-09: OpenRouter readiness reflects API key configuration without outbound calls."""
    monkeypatch.setenv("LLM_PROVIDER", "openrouter")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with TestClient(build_app(runs_dir=tmp_path)) as client:
        unready = client.get("/api/readiness")
        assert unready.status_code == 503
        assert unready.json() == {"status": "api_key_missing", "provider": "openrouter"}

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    monkeypatch.setenv("OPENROUTER_MODEL", "openai/gpt-4o-mini")
    with TestClient(build_app(runs_dir=tmp_path)) as client:
        ready = client.get("/api/readiness")
        assert ready.status_code == 200
        assert ready.json() == {"status": "ready", "provider": "openrouter"}
