"""Unit tests for pure functions in scripts/prepare_data.py (TC-DATA-01..08)."""

from __future__ import annotations

import pandas as pd
import pytest

from prepare_data import (
    CATEGORIES,
    combine_narrative,
    dedupe_passages,
    extract_source,
    make_snippet,
    tag_categories,
    to_corpus_rows,
    value_counts_dict,
)


def test_combine_narrative_handles_missing_parts():
    """TC-DATA-01: NaN parts become empty strings, and the result is stripped."""
    out = combine_narrative(pd.Series(["a", None, None]), pd.Series([None, "b", None]))
    assert out.tolist() == ["a", "b", ""]


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Pilot was UNRESPONSIVE on approach", {"pilot_incapacitation"}),
        ("flight was diverted to KJAX", {"diversion"}),
        ("the diversion was uneventful", {"diversion"}),
        ("flew over diverse terrain", set()),
        ("made a precautionary landing", {"forced_landing"}),
        ("radio failure then lost communication", {"comms_loss"}),
        ("pilot became unconscious and the plane diverted", {"pilot_incapacitation", "diversion"}),
        ("routine flight", set()),
    ],
)
def test_tag_categories_keyword_rules(text, expected):
    """TC-DATA-02: each category regex hits its positives and avoids near-miss words."""
    df = pd.DataFrame({"ev_id": ["e"], "text": [text]})
    assert set(tag_categories(df, CATEGORIES)["category"]) == expected


def test_tag_categories_does_not_mutate_input():
    """TC-DATA-03: pure function, so the input frame is unchanged."""
    df = pd.DataFrame({"ev_id": ["e"], "text": ["forced landing"]})
    before = df.copy()
    tag_categories(df, CATEGORIES)
    pd.testing.assert_frame_equal(df, before)


def test_make_snippet_collapses_whitespace_and_truncates():
    """TC-DATA-04"""
    out = make_snippet(pd.Series(["a \n\t b" + "x" * 600]), max_len=10)
    assert out.iloc[0] == "a bxxxxxxx"


def test_value_counts_dict_top_n():
    """TC-DATA-05"""
    s = pd.Series(["a", "a", "b", "c", "c", "c"])
    assert value_counts_dict(s) == {"c": 3, "a": 2, "b": 1}
    assert value_counts_dict(s, top=1) == {"c": 3}


@pytest.mark.parametrize(
    "passage,fallback,expected",
    [
        ("[14 CFR § 91.3] text", "fb", "14 CFR § 91.3"),
        ("no bracket here", "fb", "fb"),
        ("text [not at start]", "fb", "fb"),
    ],
)
def test_extract_source(passage, fallback, expected):
    """TC-DATA-06: citation comes from a leading [..] tag, otherwise from the fallback."""
    assert extract_source(passage, fallback) == expected


def test_dedupe_passages_filters_short_missing_and_duplicates():
    """TC-DATA-07"""
    long_a, long_b = "A" * 100, "B" * 100
    recs = [
        {"input": long_a},
        {"input": long_a + " tail"},
        {"input": "short"},
        {"citation": "none"},
        {"input": "  " + long_b + "  "},
    ]
    out = list(dedupe_passages(recs, min_len=80, key_len=50))
    assert [p["passage"] for p in out] == [long_a, long_b]


def test_to_corpus_rows_assigns_sequential_ids():
    """TC-DATA-08"""
    rows = list(
        to_corpus_rows(
            [
                {"passage": "[X 1] t", "citation": "c1", "domain": "d"},
                {"passage": "plain", "citation": "c2", "domain": "d"},
            ]
        )
    )
    assert [r["id"] for r in rows] == ["P00000", "P00001"]
    assert [r["source"] for r in rows] == ["X 1", "c2"]
