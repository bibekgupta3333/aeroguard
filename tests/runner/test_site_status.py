"""Time, authority and provenance contracts for independent site ledgers."""

from __future__ import annotations

import json
from itertools import permutations
from typing import Any

import pytest
from pydantic import ValidationError

from backend.runner.site_status import SiteAvailability, SiteStatusLedger


def record(record_id: str = "N1", **changes: Any) -> SiteAvailability:
    return SiteAvailability(
        **(
            {
                "record_id": record_id,
                "site_id": "site_A",
                "status": "ready",
                "source": "manual_synthetic",
                "provenance": "operator confirmed event E1",
                "confirmed": True,
                "reported_at": 0,
                "effective_at": 10,
                "expires_at": 20,
            }
            | changes
        )
    )


def test_default_unknown_and_isolation() -> None:
    """TC-SITE-01: Unknown is the default and returned maps cannot mutate run facts."""
    ledger = SiteStatusLedger(["site_A", "site_B"])
    returned = ledger.statuses(0)
    assert returned == {"site_A": "unknown", "site_B": "unknown"}
    returned["site_A"] = "ready"
    assert ledger.evidence(0) == ()
    assert ledger.version == 0
    ledger.update(record())
    assert ledger.statuses(10)["site_A"] == "ready"
    assert SiteStatusLedger(["site_A"]).statuses(10)["site_A"] == "unknown"


def test_validity_and_expiry_revisions() -> None:
    """TC-SITE-02: Use inclusive effect/exclusive expiry and version time transitions."""
    ledger = SiteStatusLedger(["site_A"])
    ledger.update(record())
    assert ledger.version == 1
    assert ledger.statuses(9.999)["site_A"] == "unknown"
    assert ledger.version == 1
    assert ledger.statuses(10)["site_A"] == "ready"
    assert ledger.version == 2
    assert len(ledger.evidence(19.999)) == 1
    assert ledger.version == 2
    assert ledger.evidence(20) == ()
    assert ledger.statuses(20)["site_A"] == "unknown"
    assert ledger.version == 3
    ledger.statuses(30)
    assert ledger.version == 3


def test_confirmation_and_capability() -> None:
    """TC-SITE-03: Charging or unconfirmed availability cannot establish landing readiness."""
    ledger = SiteStatusLedger(["site_A"])
    ledger.update(record("charging", capability="charging"))
    ledger.update(record("unconfirmed", confirmed=False))
    assert ledger.statuses(15)["site_A"] == "unknown"
    assert ledger.evidence(15) == ()
    ledger.update(record("landing"))
    ledger.update(record("charger-closed", capability="charging", status="closed"))
    assert ledger.statuses(15)["site_A"] == "ready"
    assert [fact.id for fact in ledger.evidence(15)] == ["landing"]


def test_profile_and_allowlist() -> None:
    """TC-SITE-04: Only allowlisted sites and compatible landing capabilities contribute."""
    ledger = SiteStatusLedger(["site_A"], profile_id="generic_evtol")
    ledger.update(record(compatible_profiles=("other",)))
    assert ledger.statuses(15)["site_A"] == "unknown"
    with pytest.raises(ValueError, match="unsupported"):
        ledger.update(record("bad", site_id="invented"))
    assert ledger.version == 1
    ledger.update(record("compatible", compatible_profiles=("other", "generic_evtol")))
    assert ledger.statuses(15)["site_A"] == "ready"


def test_newest_report_and_arrival_order() -> None:
    """TC-SITE-05: An out-of-order old closure cannot replace a newer readiness report."""
    history = [
        record("old-closure", status="closed", reported_at=1),
        record("new-ready", reported_at=2),
        record("unconfirmed-close", status="closed", reported_at=3, confirmed=False),
    ]
    for ordering in permutations(history):
        ledger = SiteStatusLedger(["site_A"])
        for fact in ordering:
            ledger.update(fact)
        assert ledger.statuses(15)["site_A"] == "ready"
        assert ledger.evidence(15)[0].id == "new-ready"


def test_authority_and_conservative_ties() -> None:
    """TC-SITE-06: Higher authority dominates recency and equal-time conflict closes."""
    ledger = SiteStatusLedger(["site_A"])
    ledger.update(record("authority-closure", status="closed", source_authority=2))
    ledger.update(record("new-low-ready", reported_at=5, source_authority=1))
    assert ledger.statuses(15)["site_A"] == "closed"
    ledger.update(record("new-authority-ready", reported_at=6, source_authority=2))
    assert ledger.statuses(15)["site_A"] == "ready"
    ledger.update(record("tie-unknown", status="unknown", reported_at=6, source_authority=2))
    assert ledger.statuses(15)["site_A"] == "unknown"
    ledger.update(record("tie-close", status="closed", reported_at=6, source_authority=2))
    assert ledger.statuses(15)["site_A"] == "closed"


def test_expiry_cannot_auto_reopen() -> None:
    """TC-SITE-07: Expiring a closure never resurrects an older ready confirmation."""
    ledger = SiteStatusLedger(["site_A"])
    ledger.update(record("old-ready", effective_at=0, expires_at=100))
    ledger.update(record("closure", status="closed", reported_at=1))
    assert ledger.statuses(15)["site_A"] == "closed"
    assert ledger.statuses(20)["site_A"] == "unknown"
    assert ledger.evidence(20) == ()
    ledger.update(
        record(
            "expected-reopening", reported_at=21, effective_at=22, expires_at=40, confirmed=False
        )
    )
    assert ledger.statuses(25)["site_A"] == "unknown"
    ledger.update(record("confirmed-reopening", reported_at=26, effective_at=26, expires_at=40))
    assert ledger.statuses(26)["site_A"] == "ready"


def test_future_report_and_effect() -> None:
    """TC-SITE-08: Neither future reports nor future effects establish current readiness."""
    ledger = SiteStatusLedger(["site_A"])
    ledger.update(record("late-report", reported_at=12))
    assert ledger.statuses(11)["site_A"] == "unknown"
    assert ledger.statuses(12)["site_A"] == "ready"
    ledger.update(record("future-close", status="closed", reported_at=13, effective_at=18))
    assert ledger.statuses(17)["site_A"] == "ready"
    assert ledger.statuses(18)["site_A"] == "closed"


def test_immutable_history_and_evidence_provenance() -> None:
    """TC-SITE-09: Updates are idempotent, records immutable and evidence auditable."""
    ledger = SiteStatusLedger(["site_A"])
    fact = record()
    ledger.update(fact)
    ledger.statuses(15)
    revision = ledger.version
    ledger.update(fact)
    assert ledger.version == revision
    with pytest.raises(ValueError, match="different content"):
        ledger.update(record(status="closed"))
    assert ledger.version == revision
    with pytest.raises(ValidationError, match="frozen"):
        fact.confirmed = False
    evidence = ledger.evidence(15)
    metadata = json.loads(evidence[0].text)
    assert evidence[0].id == fact.record_id
    assert metadata["source"] == "manual_synthetic"
    assert metadata["synthetic"] is True
    assert metadata["provenance"] == fact.provenance
    assert metadata["confirmed"] is True
    assert ledger.version == revision


@pytest.mark.parametrize(
    "changes",
    [
        {"reported_at": -1},
        {"effective_at": float("nan")},
        {"expires_at": float("inf")},
        {"expires_at": 10},
        {"status": "open"},
        {"source_authority": -1},
        {"confirmed": "true"},
        {"synthetic": False},
        {"compatible_profiles": ("",)},
    ],
)
def test_invalid_records(changes: dict[str, Any]) -> None:
    """TC-SITE-10: Reject invalid status, time windows, ranks and synthetic mislabeling."""
    with pytest.raises(ValidationError):
        record(**changes)


@pytest.mark.parametrize("t", [-1, float("nan"), float("inf"), True])
def test_invalid_query_time(t: float) -> None:
    """TC-SITE-11: Query time is explicit, finite and nonnegative."""
    ledger = SiteStatusLedger(["site_A"])
    with pytest.raises(ValueError, match="simulation time"):
        ledger.statuses(t)
    assert ledger.version == 0


def test_replay_and_independent_sites() -> None:
    """TC-SITE-12: Replay is deterministic and one site's facts cannot affect another."""
    ledger = SiteStatusLedger(["site_B", "site_A"])
    ledger.update(record())
    ledger.update(record("B", site_id="site_B", status="closed"))
    assert ledger.statuses(15) == {"site_A": "ready", "site_B": "closed"}
    before = ledger.evidence(15)
    ledger.statuses(25)
    assert ledger.evidence(15) == before


def test_projection_uses_only_known_reports_without_revision_changes() -> None:
    """TC-SITE-13: Arrival forecasts respect known future closures without importing hindsight."""
    ledger = SiteStatusLedger(["site_A"])
    ledger.update(record("open", effective_at=0, expires_at=200))
    ledger.update(record("close", status="closed", reported_at=1, effective_at=50, expires_at=200))
    ledger.update(record("unreported", reported_at=80, effective_at=90, expires_at=200))
    assert ledger.statuses(10)["site_A"] == "ready"
    version = ledger.version
    assert ledger.projected_statuses(100, known_at=10)["site_A"] == "closed"
    assert ledger.version == version
    assert ledger.statuses(10)["site_A"] == "ready"
    assert ledger.version == version


def test_conflicting_batch_rejects_without_partial_updates() -> None:
    """TC-SITE-14: Reject an entire conflicting batch before changing status or revision."""
    ledger = SiteStatusLedger(["site_A"])
    ledger.update(record("existing", effective_at=0, expires_at=200))
    before = ledger.statuses(10)
    version = ledger.version
    with pytest.raises(ValueError, match="record_id"):
        ledger.update_many(
            (
                record("new", status="closed", effective_at=0, expires_at=200),
                record("existing", status="closed", effective_at=0, expires_at=200),
            )
        )
    assert ledger.statuses(10) == before and ledger.version == version
    with pytest.raises(ValueError, match="record_id"):
        ledger.update_many((record("duplicate"), record("duplicate", status="closed")))
    assert ledger.statuses(10) == before and ledger.version == version
