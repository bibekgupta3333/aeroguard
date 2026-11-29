"""Shared fixtures: a tiny fake project tree with known-answer raw data."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]

LONG = " Additional regulatory text to make this passage long enough for the corpus." * 2

NARRATIVES = [
    # ev_id, narr_accp, narr_cause                         -> expected categories
    (
        "ev1",
        "The pilot became unresponsive. The airplane was diverted to KMCO.",
        None,
    ),  # incap + diversion
    (
        "ev2",
        "Engine lost power; the pilot made a forced landing in a field.",
        None,
    ),  # forced_landing
    ("ev3", "The pilot reported lost communication with ATC.", None),  # comms_loss
    ("ev4", "Normal flight ending in a hard landing.", None),  # none
    ("ev5", None, "Pilot incapacitation due to a cardiac event."),  # incap (cause only)
    (
        "ev6",
        "The pilot flew over diverse terrain without incident.",
        None,
    ),  # none ('diverse' != diversion)
]

EXPECTED_CATEGORIES = {
    "pilot_incapacitation": 2,
    "diversion": 1,
    "forced_landing": 1,
    "comms_loss": 1,
}

AEROGROUND = [
    {
        "input": "[14 CFR § 91.3] The pilot in command is directly responsible for the operation."
        + LONG,
        "citation": "14 CFR 91.3",
        "domain": "regulations",
    },
    {
        "input": "[14 CFR § 91.3] The pilot in command is directly responsible for the operation."
        + LONG,
        "citation": "14 CFR 91.3",
        "domain": "regulations",
    },  # duplicate -> dropped
    {"input": "too short", "citation": "x", "domain": "mixed"},  # < 80 chars -> dropped
    {
        "input": "Turbine engines require continuous ignition in heavy rain." + LONG,
        "citation": "FAA-H-8083-32",
        "domain": "powerplant",
    },  # no [..] -> citation fallback
    {"citation": "missing input", "domain": "mixed"},  # no input -> dropped
]


def _write_mini_project(root: Path) -> Path:
    (root / "data/interim").mkdir(parents=True)
    (root / "data/raw/faa_incap").mkdir(parents=True)
    (root / "data/raw/aeroground").mkdir(parents=True)

    pd.DataFrame(NARRATIVES, columns=["ev_id", "narr_accp", "narr_cause"]).assign(
        Aircraft_Key=1, narr_accf="", narr_inc="", lchg_date="", lchg_userid=""
    ).to_csv(root / "data/interim/ntsb_narratives.csv", index=False)

    pd.DataFrame(
        {
            "ev_id": [n[0] for n in NARRATIVES],
            "ev_date": "2020-01-01",
            "ev_state": "FL",
            "latitude": "283000N",
            "longitude": "0812000W",
            "apt_name": "TEST",
            "ev_highest_injury": "NONE",
            "unused_col": 0,
        }
    ).to_csv(root / "data/interim/ntsb_events.csv", index=False)

    pd.DataFrame(
        {
            "FLIGHT_PHASE": ["In Route", "In Route", "Approach", "Landing"],
            "DIVERSION_OCCURED": ["Yes", "No", "Yes", "No"],
            "INCAP": ["Incapacitation", "Impairment", "Impairment", "Impairment"],
            "ACCIDENT_OCCURED": ["No", "No", "Yes", "No"],
        }
    ).to_excel(root / "data/raw/faa_incap/pilot_incapacitation.xlsx", index=False)

    with open(root / "data/raw/aeroground/train.jsonl", "w") as f:
        f.writelines(json.dumps(r) + "\n" for r in AEROGROUND)
    return root


@pytest.fixture
def mini_project(tmp_path: Path) -> Path:
    return _write_mini_project(tmp_path / "proj")


@pytest.fixture(scope="session")
def scenarios_doc() -> dict:
    import yaml

    return yaml.safe_load((PROJECT_ROOT / "data/scenarios/scenarios.yaml").read_text())
