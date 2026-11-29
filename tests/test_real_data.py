"""Smoke tests on the real processed outputs; skipped when data is not downloaded (TC-DATA-20..22)."""

from __future__ import annotations

import json

import pandas as pd
import pytest

from conftest import PROJECT_ROOT

PROCESSED = PROJECT_ROOT / "data/processed"
pytestmark = [
    pytest.mark.data,
    pytest.mark.skipif(
        not (PROCESSED / "rag_corpus.jsonl").exists(),
        reason="run scripts/download_data.sh && prepare_data.py first",
    ),
]


def test_real_rag_corpus():
    """TC-DATA-20: about 4.6k unique passages with required fields."""
    rows = [json.loads(line) for line in (PROCESSED / "rag_corpus.jsonl").read_text().splitlines()]
    assert 4000 <= len(rows) <= 6366
    assert len({r["id"] for r in rows}) == len(rows)
    assert all(r["text"] and r["domain"] for r in rows[:500])


def test_real_ntsb_cases_cover_all_categories():
    """TC-DATA-21: every category is present and incapacitation has enough cases for scenario seeds."""
    df = pd.read_csv(PROCESSED / "ntsb_emergency_cases.csv", low_memory=False)
    counts = df["category"].value_counts()
    assert set(counts.index) == {
        "pilot_incapacitation",
        "comms_loss",
        "diversion",
        "forced_landing",
    }
    assert counts["pilot_incapacitation"] >= 100


def test_real_faa_stats():
    """TC-DATA-22"""
    stats = json.loads((PROCESSED / "faa_incap_stats.json").read_text())
    assert stats["n_cases"] == 1134
    assert max(stats["flight_phase"], key=stats["flight_phase"].get) == "In Route"
