from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

from backend.decision.prompt import SYSTEM_PROMPT
from backend.decision.schemas import DecisionRequest, Evidence, Proposal
from backend.decision.service import build_decision_service
from backend.planner.generator import CandidatePlan
from backend.sim.aircraft import AircraftState
from training.gen_sft import DATASET_DIR, Example

ROOT = DATASET_DIR.parents[1]


def read_split(path: Path) -> list[Example]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def replay_request(payload: dict) -> DecisionRequest:
    aircraft = AircraftState(**payload["aircraft"], speed_mps=35.0, heading_deg=0.0)
    candidates = payload["candidate_plans"]
    return DecisionRequest(
        state_version=payload["state_version"],
        t=payload["t"],
        aircraft=aircraft,
        pilot_status=payload["pilot_status"],
        atc_status=payload["atc_status"],
        notices=tuple(Evidence(**notice) for notice in payload["notices"]),
        candidate_plans=tuple(
            CandidatePlan(
                plan["plan_id"],
                plan["site"],
                (),
                plan["eta_s"],
                plan["energy_end_pct"],
                plan["reachable"],
            )
            for plan in candidates
        ),
        site_status={plan["site"]: plan["site_status"] for plan in candidates},
        reserve_pct=payload["reserve_pct"],
    )


@pytest.mark.e2e
def test_sft_reproducible_family_split(tmp_path: Path) -> None:
    """TC-SFT-01 Recreate the delivered dataset with disjoint families and shuffled plans."""
    subprocess.run(
        [sys.executable, "-m", "training.gen_sft", "--output-dir", str(tmp_path)],
        cwd=ROOT,
        check=True,
    )
    for split in ("train", "valid"):
        filename = f"{split}.jsonl"
        assert (tmp_path / filename).read_bytes() == (DATASET_DIR / filename).read_bytes()
    train = read_split(tmp_path / "train.jsonl")
    valid = read_split(tmp_path / "valid.jsonl")
    assert (len(train), len(valid)) == (225, 75)
    train_families = {row["family"] for row in train}
    valid_families = {row["family"] for row in valid}
    assert train_families.isdisjoint(valid_families)
    assert set(Counter(row["family"] for row in train + valid).values()) == {25}
    assert len({row["example_id"] for row in train + valid}) == 300
    assert len({row["messages"][1]["content"] for row in train + valid}) == 300

    choices = [
        json.loads(row["messages"][1]["content"])["candidate_plans"]
        for row in train
        if row["family"] == "multiple_ready"
    ]
    nearest_positions = {
        min(range(len(plans)), key=lambda index: plans[index]["eta_s"]) for plans in choices
    }
    assert nearest_positions == {0, 1, 2, 3}
    assert len({plan["plan_id"] for plans in choices for plan in plans}) > 50


def test_sft_labels_replay_through_backend() -> None:
    """TC-SFT-02 Replay the model-visible facts through the backend decision service."""

    async def replay() -> None:
        service = build_decision_service("rules")
        for split in ("train", "valid"):
            decisions = Counter()
            for row in read_split(DATASET_DIR / f"{split}.jsonl"):
                system, user, assistant = row["messages"]
                assert (system["role"], user["role"], assistant["role"]) == (
                    "system",
                    "user",
                    "assistant",
                )
                assert system["content"] == SYSTEM_PROMPT
                request = replay_request(json.loads(user["content"]))
                label = Proposal.parse(assistant["content"])
                attempt = await service.propose(request)
                assert attempt.proposal_json == assistant["content"]
                outcome = service.resolve(request, request, attempt)
                assert outcome.used_fallback == (label.decision == "DEFER_TO_FALLBACK")
                assert label.state_version == request.state_version
                decisions[label.decision] += 1
            assert set(decisions) == {
                "SELECT_PLAN",
                "DEFER_TO_FALLBACK",
                "CONTINUE_LOST_COMMS_POLICY",
            }

    asyncio.run(replay())


@pytest.mark.e2e
def test_review_sample_matches_dataset_and_preserves_notes(tmp_path: Path) -> None:
    """TC-SFT-03 Produce a pending 20% sample with exact dataset labels and protect review edits."""
    output = tmp_path / "sample.json"
    command = [sys.executable, "-m", "training.sample_review", "--output", str(output)]
    subprocess.run(command, cwd=ROOT, check=True)
    repeated = tmp_path / "repeated.json"
    subprocess.run([*command[:-1], str(repeated)], cwd=ROOT, check=True)
    assert output.read_bytes() == repeated.read_bytes()
    review = json.loads(output.read_text(encoding="utf-8"))
    assert len(review) == 60
    assert Counter(item["split"] for item in review) == {"train": 45, "valid": 15}
    assert len({item["example_id"] for item in review}) == 60
    assert set(Counter(item["family"] for item in review).values()) == {5}
    originals = {
        (split, row["example_id"]): row["messages"]
        for split in ("train", "valid")
        for row in read_split(DATASET_DIR / f"{split}.jsonl")
    }
    for item in review:
        messages = originals[item["split"], item["example_id"]]
        assert item["request"] == json.loads(messages[1]["content"])
        assert item["oracle_proposal"] == json.loads(messages[2]["content"])
        assert item["review_status"] == "pending"
        assert item["review_notes"] == ""

    output.write_text("review in progress\n", encoding="utf-8")
    rerun = subprocess.run(command, cwd=ROOT, capture_output=True, check=False)
    assert rerun.returncode != 0
    assert output.read_text(encoding="utf-8") == "review in progress\n"
