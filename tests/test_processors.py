"""Integration tests for DatasetProcessor classes on a mini project (TC-DATA-10..14)."""

from __future__ import annotations

import json

import pandas as pd

from conftest import EXPECTED_CATEGORIES
from prepare_data import (
    DataPaths,
    DataPipeline,
    DatasetProcessor,
    FaaStatsBuilder,
    NtsbCaseExtractor,
    RagCorpusBuilder,
    build_pipeline,
)


def test_ntsb_extractor_tags_and_joins(mini_project):
    """TC-DATA-10: categories counted correctly; event columns joined; snippet present."""
    summary = NtsbCaseExtractor(DataPaths(mini_project)).run()
    assert summary["categories"] == EXPECTED_CATEGORIES
    out = pd.read_csv(mini_project / "data/processed/ntsb_emergency_cases.csv")
    assert {"ev_id", "category", "snippet", "ev_state", "latitude"} <= set(out.columns)
    assert not {"narr_accp", "narr_cause", "text", "unused_col"} & set(out.columns)
    assert set(out.loc[out.ev_id == "ev1", "category"]) == {"pilot_incapacitation", "diversion"}
    assert "ev4" not in set(out.ev_id) and "ev6" not in set(out.ev_id)


def test_faa_stats_builder(mini_project):
    """TC-DATA-11"""
    FaaStatsBuilder(DataPaths(mini_project)).run()
    stats = json.loads((mini_project / "data/processed/faa_incap_stats.json").read_text())
    assert stats["n_cases"] == 4
    assert stats["flight_phase"]["In Route"] == 2
    assert stats["diversion"] == {"Yes": 2, "No": 2}
    assert stats["incap_type"]["Impairment"] == 3


def test_rag_corpus_builder(mini_project):
    """TC-DATA-12: dedup, filtering, ids, source fallback."""
    summary = RagCorpusBuilder(DataPaths(mini_project)).run()
    rows = [
        json.loads(line)
        for line in (mini_project / "data/processed/rag_corpus.jsonl").read_text().splitlines()
    ]
    assert summary == {"passages": 2} and len(rows) == 2
    assert rows[0]["source"] == "14 CFR § 91.3" and rows[0]["domain"] == "regulations"
    assert rows[1]["source"] == "FAA-H-8083-32"
    assert set(rows[0]) == {"id", "source", "domain", "text"}


def test_pipeline_runs_all_processors_in_order(mini_project):
    """TC-DATA-13: the factory wires all three; the pipeline returns a summary per processor."""
    results = build_pipeline(DataPaths(mini_project)).run()
    assert list(results) == ["ntsb", "faa", "rag"]


def test_pipeline_accepts_any_processor_subclass(tmp_path):
    """TC-DATA-14: open/closed seam, so a new processor plugs in without changing the pipeline."""

    class Fake(DatasetProcessor):
        name = "fake"

        def run(self) -> dict:
            return {"ok": True}

    assert DataPipeline([Fake(DataPaths(tmp_path))]).run() == {"fake": {"ok": True}}
