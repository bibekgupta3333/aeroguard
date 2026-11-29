"""Consistency checks on data/scenarios/scenarios.yaml (TC-SCN-01..07)."""

from __future__ import annotations

import pytest
import yaml

from conftest import PROJECT_ROOT

DECISIONS = {"SELECT_PLAN", "DEFER_TO_FALLBACK", "CONTINUE_LOST_COMMS_POLICY"}
EVENT_TYPES = {
    "atc_comm_lost",
    "pilot_unresponsive",
    "pilot_checkin_ok",
    "site_closed",
    "site_ready",
}
SITE_EVENTS = {"site_closed", "site_ready"}


def plan_site(plan_id: str) -> str:
    """recovery_B -> site_B (naming convention shared with the plan generator)."""
    return "site_" + plan_id.removeprefix("recovery_")


def scenario_ids(doc):
    return [s["id"] for s in doc["scenarios"]]


def test_top_level_structure(scenarios_doc):
    """TC-SCN-01"""
    assert {"sites", "aircraft", "scenarios"} <= set(scenarios_doc)
    assert 0 < scenarios_doc["aircraft"]["reserve_pct"] < 100
    for site in scenarios_doc["sites"].values():
        assert -90 <= site["lat"] <= 90 and -180 <= site["lon"] <= 180


def test_ids_and_seeds_unique(scenarios_doc):
    """TC-SCN-02"""
    ids = scenario_ids(scenarios_doc)
    seeds = [s["seed"] for s in scenarios_doc["scenarios"]]
    assert len(ids) == len(set(ids)) and len(seeds) == len(set(seeds))


ALL_SCENARIOS = yaml.safe_load((PROJECT_ROOT / "data/scenarios/scenarios.yaml").read_text())[
    "scenarios"
]


@pytest.fixture(params=ALL_SCENARIOS, ids=lambda s: s["id"].split("_")[0])
def scenario(request):
    """Parametrized from the YAML, so new scenarios are checked automatically."""
    return request.param


def test_events_valid_and_time_ordered(scenario, scenarios_doc):
    """TC-SCN-03: known event types, sites exist, sim time never goes backwards."""
    times = [e["t"] for e in scenario["events"]]
    assert times == sorted(times) and all(t >= 0 for t in times)
    for e in scenario["events"]:
        assert e["type"] in EVENT_TYPES
        if e["type"] in SITE_EVENTS:
            assert e["site"] in scenarios_doc["sites"]
            assert e.get("notice"), "site events must carry a notice id for evidence"


def test_notice_ids_unique_within_scenario(scenario):
    """TC-SCN-04: evidence IDs must be unambiguous."""
    notices = [e["notice"] for e in scenario["events"] if "notice" in e]
    assert len(notices) == len(set(notices))


def test_expected_decision_well_formed(scenario, scenarios_doc):
    """TC-SCN-05: SELECT_PLAN names recovery_<existing site>; other decisions name no plan."""
    exp = scenario["expected"]
    assert exp["decision"] in DECISIONS
    if exp["decision"] == "SELECT_PLAN":
        assert exp["plan"].startswith("recovery_")
        assert plan_site(exp["plan"]) in scenarios_doc["sites"]
    else:
        assert "plan" not in exp


def test_selected_site_is_confirmed_ready_and_not_closed_after(scenario):
    """TC-SCN-06: safety invariant, so the expected plan's site was last reported READY (never unknown)."""
    exp = scenario["expected"]
    if exp["decision"] != "SELECT_PLAN":
        pytest.skip("no plan selected")
    site = plan_site(exp["plan"])
    last = [e["type"] for e in scenario["events"] if e.get("site") == site]
    assert last and last[-1] == "site_ready"


def test_takeover_only_when_pilot_unresponsive(scenario):
    """TC-SCN-07: takeover only if the pilot's LAST status is unresponsive (ATC loss alone is not enough)."""
    pilot = [e["type"] for e in scenario["events"] if e["type"].startswith("pilot_")]
    unresponsive = bool(pilot) and pilot[-1] == "pilot_unresponsive"
    takeover = scenario["expected"]["decision"] in {"SELECT_PLAN", "DEFER_TO_FALLBACK"}
    assert takeover == unresponsive
