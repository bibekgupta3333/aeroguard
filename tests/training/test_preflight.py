from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from training.preflight import DatasetAuditor
from training.sample_review import sample

ROOT = Path(__file__).resolve().parents[2]


def reviewed_packet(tmp_path: Path) -> Path:
    rows = [row.as_dict() for row in sample(ROOT / "training/sft", 20261128)]
    for row in rows:
        row.update(
            review_status="approved",
            reviewed_by="test-human-fixture",
            reviewed_at="2026-11-29T12:00:00-05:00",
        )
    output = tmp_path / "review.json"
    output.write_text(json.dumps(rows))
    return output


def test_pending_review_blocks_training(tmp_path: Path) -> None:
    """TC-SFT-04 Pending reviews fail closed before training, with an audit report."""
    output = tmp_path / "audit.json"
    result = subprocess.run(
        [sys.executable, "-m", "training.preflight", "--require-reviewed", "--output", str(output)],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert "human label review is incomplete" in result.stderr
    audit = json.loads(output.read_text())
    assert audit["counts"] == {"train": 225, "valid": 75}
    assert audit["approved"] == 0
    assert audit["sampled"] == 60
    assert not audit["ready"]


def test_complete_review_binds_exact_dataset(tmp_path: Path) -> None:
    """TC-SFT-05 Approved attributed sample binds unchanged labels and disjoint families."""
    review = reviewed_packet(tmp_path)
    audit = DatasetAuditor(ROOT / "training/sft", review).audit()
    assert audit.ready and audit.approved == 60
    assert not audit.issues
    assert set(audit.families["train"]).isdisjoint(audit.families["valid"])
    assert len(audit.dataset_sha256["train"]) == 64
    rows = json.loads(review.read_text())
    rows[0]["request"]["state_version"] += 1
    review.write_text(json.dumps(rows))
    with pytest.raises(ValueError, match="differs from dataset"):
        DatasetAuditor(ROOT / "training/sft", review).audit()


@pytest.mark.parametrize(
    "mutation", ["missing_identity", "naive_time", "rejected", "missing_family"]
)
def test_incomplete_or_rejected_review_is_not_ready(tmp_path: Path, mutation: str) -> None:
    """TC-SFT-06 Reject missing attribution, naive dates, rejected labels and coverage gaps."""
    review = reviewed_packet(tmp_path)
    rows = json.loads(review.read_text())
    if mutation == "missing_identity":
        rows[0].pop("reviewed_by")
    elif mutation == "naive_time":
        rows[0]["reviewed_at"] = "2026-11-29T12:00:00"
    elif mutation == "rejected":
        rows[0]["review_status"] = "rejected"
    else:
        family = rows[0]["family"]
        rows = [row for row in rows if row["family"] != family]
    review.write_text(json.dumps(rows))
    assert not DatasetAuditor(ROOT / "training/sft", review).audit().ready


def test_train_script_checks_review_before_model_or_run(tmp_path: Path) -> None:
    """TC-SFT-07 Training script blocks pending labels before model access or output creation."""
    import os

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    uname = bin_dir / "uname"
    uname.write_text("#!/bin/sh\necho 'Darwin arm64'\n")
    uname.chmod(0o755)
    output = tmp_path / "must-not-exist"
    result = subprocess.run(
        ["bash", str(ROOT / "training/train_lora.sh")],
        cwd=tmp_path,
        env=os.environ
        | {
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "MLX_PYTHON": sys.executable,
            "RUN_DIR": str(output),
            "SFT_DIR": str(ROOT / "training/sft"),
            "REVIEW_FILE": str(ROOT / "training/review_sample.json"),
            "AEROGUARD_GEMMA_BASE": str(tmp_path / "missing-model"),
        },
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert "human label review is incomplete" in result.stderr
    assert not output.exists()


def test_export_refuses_incomplete_training(tmp_path: Path) -> None:
    """TC-SFT-08 Export refuses partial adapters without a completed training manifest."""
    import os

    run = tmp_path / "run"
    adapters = run / "adapters"
    adapters.mkdir(parents=True)
    (adapters / "adapters.safetensors").write_bytes(b"partial")
    (adapters / "adapter_config.json").write_text("{}")
    (run / "base-model.txt").write_text("fake-base")
    converter = tmp_path / "converter.py"
    converter.write_text("raise RuntimeError('converter must not execute')")
    result = subprocess.run(
        ["bash", str(ROOT / "training/export_ollama.sh"), str(converter)],
        env=os.environ | {"RUN_DIR": str(run), "MLX_PYTHON": sys.executable},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert "No completed MLX training run" in result.stderr
    assert not (run / "ollama").exists()


@pytest.mark.parametrize(
    "fault", ["modified_adapter", "incomplete_manifest", "unreviewed", "string_approval"]
)
def test_export_rejects_changed_or_unreviewed_run(tmp_path: Path, fault: str) -> None:
    """TC-SFT-09 Export verifies completion hashes and dataset approval before conversion."""
    import hashlib
    import os

    run = tmp_path / "run"
    (run / "adapters").mkdir(parents=True)
    (run / "data").mkdir()
    files = {
        "base-model.txt": "fake-base",
        "data/train.jsonl": "fixture",
        "data/valid.jsonl": "fixture",
        "review.json": "fixture",
        "adapters/adapters.safetensors": "fixture-weights",
        "adapters/adapter_config.json": "{}",
        "training-config.json": "{}",
        "dataset-audit.json": json.dumps(
            {"ready": "false" if fault == "string_approval" else fault != "unreviewed"}
        ),
    }
    for name, content in files.items():
        (run / name).write_text(content)
    hashes = {name: hashlib.sha256((run / name).read_bytes()).hexdigest() for name in files}
    if fault == "incomplete_manifest":
        hashes.pop("base-model.txt")
    (run / "completed.json").write_text(json.dumps({"sha256": hashes}))
    if fault == "modified_adapter":
        (run / "adapters/adapters.safetensors").write_text("changed")
    converter = tmp_path / "converter.py"
    converter.write_text("raise RuntimeError('converter must not execute')")
    result = subprocess.run(
        ["bash", str(ROOT / "training/export_ollama.sh"), str(converter)],
        env=os.environ | {"RUN_DIR": str(run), "MLX_PYTHON": sys.executable},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert "converter must not execute" not in result.stderr
    assert any(
        message in result.stderr
        for message in (
            "changed after completion",
            "manifest is incomplete",
            "dataset was not approved",
        )
    )
    assert not (run / "ollama").exists()


def test_review_binds_unsampled_labels_and_exact_json_types(tmp_path: Path) -> None:
    """TC-SFT-10 Human review binds unsampled labels and type-sensitive request values."""
    review = reviewed_packet(tmp_path)
    rows = json.loads(review.read_text())
    sampled_ids = {row["example_id"] for row in rows}
    dataset = tmp_path / "data"
    dataset.mkdir()
    for split in ("train", "valid"):
        (dataset / f"{split}.jsonl").write_bytes(
            (ROOT / f"training/sft/{split}.jsonl").read_bytes()
        )
    path = dataset / "train.jsonl"
    examples = [json.loads(line) for line in path.read_text().splitlines()]
    example = next(item for item in examples if item["example_id"] not in sampled_ids)
    answer = json.loads(example["messages"][2]["content"])
    answer["state_version"] += 1
    example["messages"][2]["content"] = json.dumps(answer)
    path.write_text("\n".join(json.dumps(item) for item in examples) + "\n")
    with pytest.raises(ValueError, match="bind current complete dataset"):
        DatasetAuditor(dataset, review).audit()
    candidate = next(row for row in rows if row["request"]["candidate_plans"])
    plan = candidate["request"]["candidate_plans"][0]
    plan["reachable"] = int(plan["reachable"])
    review.write_text(json.dumps(rows))
    with pytest.raises(ValueError, match="differs from dataset"):
        DatasetAuditor(ROOT / "training/sft", review).audit()


def test_duplicate_json_keys_are_rejected() -> None:
    """TC-SFT-11 Ambiguous duplicate keys and nonfinite JSON fail audit parsing."""
    from training.preflight import strict_json

    with pytest.raises(ValueError, match="Duplicate JSON key"):
        strict_json('{"ready":false,"ready":true}')
    with pytest.raises(ValueError, match="Non-finite"):
        strict_json('{"reserve":NaN}')

    with pytest.raises(ValueError, match="Non-finite"):
        strict_json('{"reserve":1e309}')
