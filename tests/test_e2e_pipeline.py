"""End-to-end: run the real CLI script as a subprocess on a mini project (TC-E2E-01..02)."""

from __future__ import annotations

import subprocess
import sys

import pytest

from conftest import PROJECT_ROOT

SCRIPT = PROJECT_ROOT / "scripts/prepare_data.py"
OUTPUTS = ["ntsb_emergency_cases.csv", "faa_incap_stats.json", "rag_corpus.jsonl"]


def run_cli(root):
    return subprocess.run(
        [sys.executable, "-I", str(SCRIPT), "--root", str(root)],
        capture_output=True,
        text=True,
        timeout=120,
    )


@pytest.mark.e2e
def test_cli_raw_to_processed(mini_project):
    """TC-E2E-01: raw files in -> exit 0, all 3 outputs written, summary printed."""
    res = run_cli(mini_project)
    assert res.returncode == 0, res.stderr
    for name in OUTPUTS:
        assert (mini_project / "data/processed" / name).stat().st_size > 0
    assert "ntsb:" in res.stdout and "faa:" in res.stdout and "rag: {'passages': 2}" in res.stdout
    assert "Warning" not in res.stderr


@pytest.mark.e2e
def test_cli_is_idempotent(mini_project):
    """TC-E2E-02: a second run produces byte-identical outputs."""
    assert run_cli(mini_project).returncode == 0
    first = {n: (mini_project / "data/processed" / n).read_bytes() for n in OUTPUTS}
    assert run_cli(mini_project).returncode == 0
    second = {n: (mini_project / "data/processed" / n).read_bytes() for n in OUTPUTS}
    assert first == second


@pytest.mark.e2e
def test_cli_fails_loudly_on_missing_input(tmp_path):
    """TC-E2E-03: no raw data -> non-zero exit (never silently writes empty outputs)."""
    res = run_cli(tmp_path)
    assert res.returncode != 0
    assert "FileNotFoundError" in res.stderr
