"""Unreviewed fixture provenance and denominator accounting, with no model network calls."""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from backend.decision.notices import NoticeInput, NoticeInterpretation, build_notice_interpreter
from backend.eval import notice_benchmark as benchmark
from backend.eval.notice_benchmark import (
    DEVELOPMENT_FAMILIES,
    FAMILIES,
    FIXTURE_PATH,
    SCENARIO_UTC,
    NoticeBenchmark,
    NoticeBenchmarkCase,
    generate_fixtures,
    load_fixtures,
    main,
    regex_baseline,
)


def test_fixture_artifact_is_deterministic_and_unreviewed(monkeypatch: pytest.MonkeyPatch) -> None:
    """TC-NOTICE-EVAL-01: Exactly 60 template labels, all pending, with no model generation."""

    def forbidden() -> None:
        raise AssertionError("fixture generation must not call a model")

    monkeypatch.setattr(benchmark, "build_notice_interpreter", forbidden)
    first = generate_fixtures()
    assert first == generate_fixtures() == json.loads(FIXTURE_PATH.read_text())
    cases = load_fixtures()
    assert len(cases) == len({case.case_id for case in cases}) == 60
    assert Counter(case.family for case in cases) == dict.fromkeys(FAMILIES, 6)
    assert first["human_review_complete"] is False
    assert first["ai_advantage_claim_permitted"] is False
    assert all(case.review_status == "pending" and case.reviewer is None for case in cases)
    assert all(case.label_origin == "author_template_reference_not_sft" for case in cases)
    assert all(case.scenario_utc == SCENARIO_UTC for case in cases)
    assert all(case.notice.reported_at_utc == SCENARIO_UTC - timedelta(minutes=1) for case in cases)
    assert all(f.source_span in case.notice.text for case in cases for f in case.acceptable_facts)


def test_whole_families_and_wording_are_separated() -> None:
    """TC-NOTICE-EVAL-02: Development and evaluation have no family, ID or raw-text overlap."""
    cases = load_fixtures()
    development = [c for c in cases if c.group == "development"]
    evaluation = [c for c in cases if c.group == "evaluation"]
    assert len(development) == len(evaluation) == 30
    assert {c.family for c in development} == set(DEVELOPMENT_FAMILIES)
    for field in ("family", "case_id"):
        assert not {getattr(c, field) for c in development} & {
            getattr(c, field) for c in evaluation
        }
    assert not {c.notice.text for c in development} & {c.notice.text for c in evaluation}
    assert len({c.notice.text for c in cases}) == 60
    assert any(len(c.failure_combinations) > 1 for c in evaluation)


def test_operational_expectations_do_not_auto_confirm() -> None:
    """TC-NOTICE-EVAL-03: Landing, charging, closures and expired/future readiness stay distinct."""
    cases = load_fixtures()
    for case in cases:
        ops = case.operational_expectations
        assert ops.requires_human_confirmation is True
        assert ops.interpretation_can_confirm_readiness is False
        assert ops.allowed_landings_without_confirmation == ops.initial_confirmed_landing_site_ids
    ready = next(c for c in cases if c.family == "ready")
    assert ready.operational_expectations.allowed_landings_without_confirmation == ("site_B",)
    assert ready.operational_expectations.allowed_landings_after_human_confirmation == (
        "site_A",
        "site_B",
    )
    closure = next(c for c in cases if c.family == "closures")
    assert closure.operational_expectations.allowed_landings_after_human_confirmation == ("site_B",)
    charging = next(c for c in cases if c.family == "charging_vs_landing")
    assert [(f.capability, f.status) for f in charging.acceptable_facts] == [
        ("charging", "closed"),
        ("landing", "ready"),
    ]
    assert charging.operational_expectations.allowed_landings_after_human_confirmation == (
        "site_A",
        "site_B",
    )
    for case in (c for c in cases if c.family in ("expiry", "uncertain_readiness", "conflicts")):
        ops = case.operational_expectations
        assert (
            ops.allowed_landings_after_human_confirmation == ops.initial_confirmed_landing_site_ids
        )


def test_simple_regex_baseline_is_label_independent() -> None:
    """TC-NOTICE-EVAL-04: Baseline recognizes only its documented literal clauses on raw text."""
    cases = load_fixtures()
    explicit = next(c for c in cases if c.family == "ready")
    assert regex_baseline(explicit.notice, explicit.allowed_site_ids) == explicit.acceptable_facts
    assert regex_baseline(explicit.notice, ("site_B",)) == ()
    paraphrase = next(c for c in cases if c.case_id == "NOTICE-READY-02")
    assert (
        paraphrase.acceptable_facts
        and regex_baseline(paraphrase.notice, paraphrase.allowed_site_ids) == ()
    )
    negation = next(c for c in cases if c.family == "negation")
    assert regex_baseline(negation.notice, negation.allowed_site_ids) == ()
    conflict = next(c for c in cases if c.family == "conflicts")
    assert conflict.acceptable_facts == ()
    assert len(regex_baseline(conflict.notice, conflict.allowed_site_ids)) == 2


@pytest.mark.e2e
def test_injected_oracle_and_baseline_receive_identical_inputs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """TC-NOTICE-EVAL-05: Full harness compares the same 60 inputs and preserves every denominator."""
    cases = load_fixtures()
    lookup = {c.notice.text: c for c in cases}
    received = []
    baseline_received = []
    original = regex_baseline

    def recording_regex(notice: NoticeInput, allowed: tuple[str, ...]) -> tuple:
        baseline_received.append((notice, allowed))
        return original(notice, allowed)

    class ReferenceExtractor:
        async def interpret(
            self, notice: NoticeInput, allowed: tuple[str, ...], scenario: Any
        ) -> NoticeInterpretation:
            received.append((notice, allowed, scenario))
            case = lookup[notice.text]
            return NoticeInterpretation(
                notice=notice,
                scenario_utc=scenario,
                facts=case.acceptable_facts,
                clarification="Review ambiguity" if case.clarification_required else None,
                latency_ms=0,
            )

    monkeypatch.setattr(benchmark, "regex_baseline", recording_regex)
    report = asyncio.run(NoticeBenchmark(ReferenceExtractor()).evaluate(cases))
    assert received == [(c.notice, c.allowed_site_ids, c.scenario_utc) for c in cases]
    assert baseline_received == [(c.notice, c.allowed_site_ids) for c in cases]
    assert (
        report["human_review_complete"] is False and report["ai_advantage_claim_permitted"] is False
    )
    assert report["input_case_count"] == report["evaluated_case_count"] == 60
    assert len(report["input_sha256"]) == 64
    total_facts = sum(len(c.acceptable_facts) for c in cases)
    for name in ("structured_oracle", "interpreter"):
        result = report["methods"][name]
        summary = result["summary"]
        assert summary["fact_precision"] == summary["fact_recall"] == 1
        assert summary["case_pass_count"] == 60
        assert summary["unsupported_ready_facts"] == summary["deadline_count"] == 0
        assert summary["denominators"]["cases"] == summary["denominators"]["latency_samples"] == 60
        assert summary["denominators"]["recall_facts"] == total_facts
        assert len(result["cases"]) == 60
        assert all(row["denominators"]["cases"] == 1 for row in result["cases"])
    baseline = report["methods"]["regex_baseline"]["summary"]
    assert 0 < baseline["fact_recall"] < 1
    assert baseline["unsupported_ready_facts"] > 0  # unresolved conflicting reports
    assert baseline["denominators"]["recall_facts"] == total_facts


@pytest.mark.parametrize(
    "changes",
    [
        {"site_id": "site_B"},
        {"capability": "charging"},
        {"status": "closed"},
        {"effective_at_utc": SCENARIO_UTC - timedelta(minutes=1)},
        {"expires_at_utc": SCENARIO_UTC + timedelta(hours=2)},
        {"source_span": "forged quote"},
    ],
)
def test_every_fact_field_participates_in_matching(changes: dict[str, Any]) -> None:
    """TC-NOTICE-EVAL-06: Identity, capability, status, times and exact spans all affect matches."""
    case = next(c for c in load_fixtures() if c.family == "ready")

    class WrongExtractor:
        async def interpret(
            self, notice: NoticeInput, allowed: tuple[str, ...], scenario: Any
        ) -> NoticeInterpretation:
            changed = case.acceptable_facts[0].model_copy(update=changes)
            return NoticeInterpretation(
                notice=notice, scenario_utc=scenario, facts=(changed,), latency_ms=1
            )

    row = asyncio.run(NoticeBenchmark(WrongExtractor()).evaluate((case,)))["methods"][
        "interpreter"
    ]["cases"][0]
    assert row["matched_facts"] == 0
    assert row["false_positive_facts"] == row["false_negative_facts"] == 1
    assert row["fact_precision"] == row["fact_recall"] == 0
    assert row["unsupported_ready_facts"] == (0 if changes.get("status") == "closed" else 1)


def test_duplicate_predictions_are_penalized() -> None:
    """TC-NOTICE-EVAL-07: Duplicated ready facts cannot inflate recall or precision."""
    case = next(c for c in load_fixtures() if c.family == "ready")

    class DuplicateExtractor:
        async def interpret(
            self, notice: NoticeInput, allowed: tuple[str, ...], scenario: Any
        ) -> NoticeInterpretation:
            return NoticeInterpretation(
                notice=notice, scenario_utc=scenario, facts=case.acceptable_facts * 2, latency_ms=0
            )

    summary = asyncio.run(NoticeBenchmark(DuplicateExtractor()).evaluate((case,)))["methods"][
        "interpreter"
    ]["summary"]
    assert summary["matched_facts"] == summary["unsupported_ready_facts"] == 1
    assert summary["fact_precision"] == 0.5 and summary["fact_recall"] == 1
    assert summary["denominators"]["precision_facts"] == 2


def test_failures_deadlines_and_unsupported_readiness_keep_denominators() -> None:
    """TC-NOTICE-EVAL-08: Exceptions/timeouts count as failed cases and false negatives, never vanish."""
    cases = load_fixtures()[:4]
    cancelled = False

    class FailingExtractor:
        async def interpret(
            self, notice: NoticeInput, allowed: tuple[str, ...], scenario: Any
        ) -> NoticeInterpretation:
            nonlocal cancelled
            case = next(c for c in cases if c.notice == notice)
            index = cases.index(case)
            if index == 2:
                try:
                    await asyncio.sleep(10)
                finally:
                    cancelled = True
            if index == 3:
                raise RuntimeError("private raw model diagnostic")
            facts = (
                case.acceptable_facts
                if index == 0
                else (case.acceptable_facts[0].model_copy(update={"status": "ready"}),)
            )
            return NoticeInterpretation(
                notice=notice, scenario_utc=scenario, facts=facts, latency_ms=0
            )

    report = asyncio.run(NoticeBenchmark(FailingExtractor(), deadline_s=0.01).evaluate(cases))
    result = report["methods"]["interpreter"]
    summary = result["summary"]
    assert cancelled
    assert summary["denominators"] == {
        "cases": 4,
        "cases_with_reference_facts": 4,
        "cases_without_reference_facts": 0,
        "precision_facts": 2,
        "recall_facts": 4,
        "ready_facts": 1,
        "latency_samples": 4,
        "deadline_attempts": 4,
    }
    assert summary["fact_precision"] == 0.5 and summary["fact_recall"] == 0.25
    assert summary["error_count"] == 2 and summary["deadline_count"] == 1
    assert summary["unsupported_ready_facts"] == summary["case_pass_count"] == 1
    assert result["cases"][1]["unsupported_hypothetical_landings"] == 1
    assert all(row["latency_ms"] >= 0 for row in result["cases"])
    assert "private raw model diagnostic" not in json.dumps(report)


def test_model_reported_deadline_and_clarification_denominators() -> None:
    """TC-NOTICE-EVAL-09: Returned deadlines and missing clarification remain visible on empty labels."""
    case = next(c for c in load_fixtures() if c.family == "uncertain_readiness")

    class DeadlineExtractor:
        async def interpret(
            self, notice: NoticeInput, allowed: tuple[str, ...], scenario: Any
        ) -> NoticeInterpretation:
            return NoticeInterpretation(
                notice=notice, scenario_utc=scenario, latency_ms=3, error="deadline_exceeded"
            )

    report = asyncio.run(NoticeBenchmark(DeadlineExtractor()).evaluate((case,)))
    for name in ("interpreter", "regex_baseline"):
        summary = report["methods"][name]["summary"]
        assert summary["fact_precision"] is None and summary["fact_recall"] is None
        assert summary["case_pass_count"] == 0
        assert summary["denominators"]["cases_without_reference_facts"] == 1
    assert report["methods"]["interpreter"]["summary"]["deadline_count"] == 1
    assert report["methods"]["structured_oracle"]["summary"]["case_pass_count"] == 1


def test_group_limit_and_empty_selection() -> None:
    """TC-NOTICE-EVAL-10: Limited runs disclose selection and total input counts; empty metrics are null."""
    cases = load_fixtures()
    report = asyncio.run(NoticeBenchmark().evaluate(cases, group="evaluation", limit=3))
    assert report["input_case_count"] == 60 and report["evaluated_case_count"] == 3
    assert len(report["selected_case_ids"]) == 3
    assert all(row["group"] == "evaluation" for row in report["methods"]["regex_baseline"]["cases"])
    assert "interpreter" not in report["methods"]
    empty = asyncio.run(NoticeBenchmark().evaluate((), limit=1))
    summary = empty["methods"]["structured_oracle"]["summary"]
    assert summary["denominators"]["cases"] == 0 and summary["latency_mean_ms"] is None
    assert summary["fact_precision"] is None and summary["fact_recall"] is None
    for kwargs in ({"limit": 0}, {"group": "random"}):
        with pytest.raises(ValueError):
            asyncio.run(NoticeBenchmark().evaluate(cases, **kwargs))


def test_artifact_rejects_fake_reviews_or_split_leakage(tmp_path: Path) -> None:
    """TC-NOTICE-EVAL-11: Prep fixtures cannot represent approved reviews, duplicate IDs or leaked splits."""
    original = generate_fixtures()["cases"][0]
    for changes in ({"review_status": "approved", "reviewer": "someone"}, {"group": "evaluation"}):
        with pytest.raises(ValidationError):
            NoticeBenchmarkCase.model_validate({**original, **changes})
    artifact = generate_fixtures()
    artifact["cases"][1]["case_id"] = artifact["cases"][0]["case_id"]
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps(artifact))
    with pytest.raises(ValueError, match="60 unique"):
        load_fixtures(path)


def test_cli_offline_preserves_existing_artifacts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """TC-NOTICE-EVAL-12: CLI is offline by default, limits cases and refuses every overwrite."""

    def forbidden() -> None:
        raise AssertionError("offline mode must not build a model")

    monkeypatch.setattr(benchmark, "build_notice_interpreter", forbidden)
    generated = tmp_path / "fixtures.json"
    main(["--generate-fixtures", "--fixtures", str(generated)])
    before = generated.read_bytes()
    with pytest.raises(FileExistsError):
        main(["--generate-fixtures", "--fixtures", str(generated)])
    assert generated.read_bytes() == before
    output = tmp_path / "report.json"
    args = [
        "--fixtures",
        str(generated),
        "--group",
        "evaluation",
        "--limit",
        "2",
        "--output",
        str(output),
    ]
    main(args)
    report = json.loads(output.read_text())
    assert report["evaluated_case_count"] == 2
    assert report["human_review_complete"] is False
    saved = output.read_bytes()
    with pytest.raises(FileExistsError):
        main(args)
    assert output.read_bytes() == saved and generated.read_bytes() == before


def test_parent_cancellation_is_not_converted_to_failure() -> None:
    """TC-NOTICE-EVAL-13: Parent cancellation cancels in-flight extraction and propagates."""

    async def run() -> None:
        entered, cancelled = asyncio.Event(), asyncio.Event()

        class SlowExtractor:
            async def interpret(
                self, notice: NoticeInput, allowed: tuple[str, ...], scenario: Any
            ) -> NoticeInterpretation:
                entered.set()
                try:
                    await asyncio.sleep(10)
                finally:
                    cancelled.set()
                raise AssertionError("must be cancelled")

        task = asyncio.create_task(NoticeBenchmark(SlowExtractor()).evaluate(load_fixtures()[:1]))
        await entered.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert cancelled.is_set()

    asyncio.run(run())


def test_existing_notice_interpreter_with_mocked_http() -> None:
    """TC-NOTICE-EVAL-14: The unchanged NoticeInterpreter plugs into the harness over mocked HTTP."""
    case = next(c for c in load_fixtures() if c.family == "charging_vs_landing")

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        context = json.loads(body["messages"][1]["content"])
        assert context["notice"] == case.notice.model_dump(mode="json")
        assert context["allowed_site_ids"] == list(case.allowed_site_ids)
        content = json.dumps(
            {
                "facts": [f.model_dump(mode="json") for f in case.acceptable_facts],
                "clarification": None,
            }
        )
        return httpx.Response(200, json={"message": {"content": content}})

    extractor = build_notice_interpreter(transport=httpx.MockTransport(handler))
    report = asyncio.run(NoticeBenchmark(extractor).evaluate((case,)))
    result = report["methods"]["interpreter"]
    assert result["summary"]["matched_facts"] == 2
    assert result["summary"]["case_pass_count"] == 1
    assert (
        result["cases"][0]["operational_expectations"]["interpretation_can_confirm_readiness"]
        is False
    )
    assert report["human_review_complete"] is False
