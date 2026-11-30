"""Mocked HTTP evaluation of the saved validation split; never calls a live model."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest

from backend.decision.schemas import Proposal, proposal_rationale
from training import evaluate_ollama as evaluation

DATASET = Path(__file__).resolve().parents[2] / "training" / "sft"


@pytest.fixture
def examples() -> tuple[evaluation.EvaluationExample, ...]:
    return evaluation.ValidationDataset(DATASET).load()


def response_for(example: evaluation.EvaluationExample, **updates: Any) -> httpx.Response:
    payload = example.expected.model_dump(mode="json") | updates
    return httpx.Response(200, json={"message": {"content": json.dumps(payload)}})


def test_saved_split_reconstruction_and_unrestricted_http(
    examples: tuple[evaluation.EvaluationExample, ...],
) -> None:
    """TC-SFT-EVAL-01: Replay all held-out rows for two models with no label or schema leakage."""
    saved = [json.loads(line) for line in (DATASET / "valid.jsonl").read_text().splitlines()]
    train_families = {
        json.loads(line)["family"] for line in (DATASET / "train.jsonl").read_text().splitlines()
    }
    assert train_families.isdisjoint(example.family for example in examples)
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        index = len(calls) % len(examples)
        calls.append(body)
        assert str(request.url) == "http://test.invalid/prefix/api/chat"
        assert body["messages"] == saved[index]["messages"][:-1]
        assert body["format"] == "json"
        assert body["stream"] is False
        assert body["options"] == {"temperature": 0, "num_predict": 200}
        return response_for(examples[index])

    evaluator = evaluation.OllamaEvaluator(
        base_url="http://test.invalid/prefix/", transport=httpx.MockTransport(handler)
    )
    report = asyncio.run(evaluator.evaluate(["base", "adapted"], examples))
    assert len(calls) == 2 * len(examples)
    for model in ("base", "adapted"):
        result = report["models"][model]
        assert result["attempted"] == len(examples)
        assert result["rates"]["decision_plan_correct"] == 1.0
        assert result["rates"]["state_version_valid"] == 1.0
        assert result["rates"]["evidence_valid"] == 1.0
        assert sum(family["attempted"] for family in result["per_family"].values()) == len(examples)
        assert [row["example_id"] for row in result["rows"]] == [e.example_id for e in examples]
        assert {row["family"] for row in result["rows"]} == set(result["per_family"])
        assert 0 <= result["latency_ms"]["median"] <= result["latency_ms"]["p95"]
    first = examples[0]
    payload = json.loads(saved[0]["messages"][1]["content"])
    assert first.request.state_version == payload["state_version"]
    assert first.request.aircraft.battery_pct == payload["aircraft"]["battery_pct"]
    assert first.request.reserve_pct == payload["reserve_pct"]
    assert first.request.site_status == {
        p["site"]: p["site_status"] for p in payload["candidate_plans"]
    }
    assert [p.plan_id for p in first.request.candidate_plans] == [
        p["plan_id"] for p in payload["candidate_plans"]
    ]


def test_scoring_keeps_answer_and_validity_independent(
    examples: tuple[evaluation.EvaluationExample, ...],
) -> None:
    """TC-SFT-EVAL-02: Wrong versions and invented evidence do not change decision/plan equality."""
    example = examples[0]
    proposal = Proposal.parse(
        json.dumps(
            example.expected.model_dump(mode="json")
            | {
                "state_version": example.request.state_version + 1,
                "evidence_ids": ["invented"],
            }
        )
    )
    scores = evaluation.score_proposal(
        proposal, example.expected, example.request, example.procedures
    )
    assert scores == {
        "decision_correct": True,
        "plan_correct": True,
        "decision_plan_correct": True,
        "state_version_valid": False,
        "evidence_valid": False,
    }
    for evidence in (*example.request.notices, *example.procedures):
        cited = example.expected.model_copy(update={"evidence_ids": (evidence.id,)})
        assert evaluation.score_proposal(
            cited, example.expected, example.request, example.procedures
        )["evidence_valid"]
    payload = json.loads(example.messages[1]["content"])
    del payload["candidate_plans"][0]["site_status"]
    restored = evaluation.reconstruct_request(payload)
    assert restored.site_status[payload["candidate_plans"][0]["site"]] == "UNKNOWN"


def test_wrong_answers_and_failures_stay_in_family_denominators(
    examples: tuple[evaluation.EvaluationExample, ...],
) -> None:
    """TC-SFT-EVAL-03: Count wrong plans, wrong decisions, malformed output and HTTP failure."""
    selected = tuple(
        replace(examples[0], example_id=str(i), family="a" if i < 2 else "b") for i in range(6)
    )
    replies = iter(
        [
            response_for(selected[0]),
            response_for(selected[1], plan_id="invented_plan"),
            response_for(
                selected[2],
                decision="DEFER_TO_FALLBACK",
                plan_id=None,
                rationale=proposal_rationale("DEFER_TO_FALLBACK"),
            ),
            httpx.Response(200, json={"message": {"content": "not JSON"}}),
            httpx.Response(200, json={"message": {"content": []}}),
            httpx.Response(503),
        ]
    )
    evaluator = evaluation.OllamaEvaluator(transport=httpx.MockTransport(lambda _: next(replies)))
    result = asyncio.run(evaluator.evaluate(["model"], selected))["models"]["model"]
    assert result["attempted"] == 6
    assert result["counts"]["decision_correct"] == 2
    assert result["counts"]["plan_correct"] == 1
    assert result["rates"]["decision_plan_correct"] == 1 / 6
    assert result["counts"]["malformed"] == 2
    assert result["counts"]["http_error"] == 1
    assert result["per_family"]["a"]["rates"]["decision_plan_correct"] == 0.5
    assert result["per_family"]["b"]["attempted"] == 4
    assert result["per_family"]["b"]["rates"]["decision_plan_correct"] == 0
    assert all(not row["malformed"] for row in result["rows"][:3])


@pytest.mark.parametrize("failure", ["wall", "http_timeout", "connection", "envelope", "schema"])
def test_deadlines_and_transport_failures(
    examples: tuple[evaluation.EvaluationExample, ...],
    failure: str,
) -> None:
    """TC-SFT-EVAL-04: Wall deadlines cancel pending HTTP and every failure is a scored attempt."""
    cancelled = []

    async def handler(request: httpx.Request) -> httpx.Response:
        if failure == "wall":
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.append(True)
        if failure == "http_timeout":
            raise httpx.ReadTimeout("mock timeout", request=request)
        if failure == "connection":
            raise httpx.ConnectError("mock offline", request=request)
        if failure == "envelope":
            return httpx.Response(200, content=b"invalid envelope")
        return response_for(examples[0], rationale="unsupported rationale")

    evaluator = evaluation.OllamaEvaluator(deadline_s=0.03, transport=httpx.MockTransport(handler))
    result = asyncio.run(evaluator.evaluate(["model"], examples[:1]))["models"]["model"]
    row = result["rows"][0]
    expected_error = {
        "wall": "deadline_exceeded",
        "http_timeout": "deadline_exceeded",
        "connection": "http_error",
        "envelope": "malformed",
        "schema": "malformed",
    }[failure]
    assert row["error"] == expected_error
    assert result["counts"][expected_error] == result["attempted"] == 1
    assert result["rates"]["decision_plan_correct"] == 0
    assert not row["state_version_valid"] and not row["evidence_valid"]
    if failure == "wall":
        assert cancelled == [True]


def test_latency_summary() -> None:
    """TC-SFT-EVAL-05: Median and nearest-rank p95 include failed attempts."""
    rows = [
        dict.fromkeys(
            (
                "decision_correct",
                "plan_correct",
                "decision_plan_correct",
                "state_version_valid",
                "evidence_valid",
                "malformed",
                "deadline_exceeded",
                "http_error",
            ),
            False,
        )
        | {"latency_ms": i, "deadline_exceeded": i == 20}
        for i in range(1, 21)
    ]
    summary = evaluation.summarize_rows(rows)
    assert summary["latency_ms"] == {"median": 10.5, "p95": 19}
    assert summary["rates"]["deadline_exceeded"] == 0.05
    assert evaluation.summarize_rows([])["latency_ms"] == {"median": None, "p95": None}


@pytest.mark.e2e
def test_cli_explicit_output_and_no_overwrite(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    examples: tuple[evaluation.EvaluationExample, ...],
) -> None:
    """TC-SFT-EVAL-06: CLI limits rows, writes only an explicit new path, otherwise emits JSON."""
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return response_for(examples[0])

    def factory(**kwargs: Any) -> evaluation.OllamaEvaluator:
        return evaluation.OllamaEvaluator(**kwargs, transport=httpx.MockTransport(handler))

    monkeypatch.setattr(evaluation, "build_evaluator", factory)
    monkeypatch.chdir(tmp_path)
    args = ["--models", "base", "adapted", "--dataset-dir", str(DATASET), "--limit", "1"]
    evaluation.main(args)
    stdout = json.loads(capsys.readouterr().out)
    assert stdout["models"]["base"]["attempted"] == 1
    assert list(tmp_path.iterdir()) == []
    output = tmp_path / "report.json"
    evaluation.main(args + ["--output", str(output)])
    assert capsys.readouterr().out == ""
    assert json.loads(output.read_text())["models"]["adapted"]["attempted"] == 1
    original = output.read_bytes()
    with pytest.raises(SystemExit):
        evaluation.main(args + ["--output", str(output)])
    assert output.read_bytes() == original
    assert len(calls) == 4


@pytest.mark.parametrize(
    "flag,value",
    [
        ("--limit", "0"),
        ("--limit", "-1"),
        ("--deadline-s", "0"),
        ("--deadline-s", "nan"),
        ("--deadline-s", "inf"),
    ],
)
def test_cli_rejects_invalid_bounds(flag: str, value: str) -> None:
    """TC-SFT-EVAL-07: Executable module rejects nonpositive limits and nonfinite deadlines."""
    result = subprocess.run(
        [sys.executable, "-m", "training.evaluate_ollama", "--models", "mock", flag, value],
        cwd=DATASET.parents[1],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert "positive" in result.stderr


def test_invalid_dataset_fails_before_http(tmp_path: Path) -> None:
    """TC-SFT-EVAL-08: Invalid or empty validation inputs fail explicitly rather than disappearing."""
    dataset = evaluation.ValidationDataset(tmp_path)
    path = tmp_path / "valid.jsonl"
    path.write_text("{}\n")
    with pytest.raises(ValueError, match="valid.jsonl:1"):
        dataset.load()
    path.write_text("")
    with pytest.raises(ValueError, match="empty"):
        dataset.load()
