"""Run-local, deterministic site facts on an explicit simulation clock."""

from __future__ import annotations

import json
from collections.abc import Iterable
from math import isfinite
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.decision.schemas import Evidence


class SiteAvailability(BaseModel):
    """Immutable fact; confirmation and authority must be assigned by trusted code.

    Times are simulation seconds. Validity is [effective_at, expires_at).
    Manual scenario events use source='manual_synthetic', synthetic=True and retain
    their event ID or operator confirmation in provenance. Charging is independent
    of landing. An expected reopening must remain unconfirmed until reviewed.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    record_id: str = Field(min_length=1)
    site_id: str = Field(min_length=1)
    status: Literal["unknown", "ready", "closed"]
    capability: Literal["landing", "charging"] = "landing"
    compatible_profiles: tuple[str, ...] = ("generic_evtol",)
    source: str = Field(min_length=1)
    provenance: str = Field(min_length=1)
    synthetic: bool = Field(default=True, strict=True)
    source_authority: int = Field(default=0, ge=0, strict=True)
    confirmed: bool = Field(default=False, strict=True)
    reported_at: float = Field(ge=0)
    effective_at: float = Field(ge=0)
    expires_at: float = Field(ge=0)

    @model_validator(mode="after")
    def validate_window(self) -> Self:
        if self.expires_at <= self.effective_at:
            raise ValueError("expires_at must be after effective_at")
        if self.source == "manual_synthetic" and not self.synthetic:
            raise ValueError("manual_synthetic events must be labeled synthetic")
        if any(not profile.strip() for profile in self.compatible_profiles):
            raise ValueError("compatible profile IDs cannot be empty")
        return self


# ---------- pure functions ----------
def _priority(record: SiteAvailability) -> tuple[int, float, float, int, str]:
    # Lexical ID only resolves otherwise equivalent facts independently of arrival order.
    conservative_rank = {"ready": 0, "unknown": 1, "closed": 2}
    return (
        record.source_authority,
        record.reported_at,
        record.effective_at,
        conservative_rank[record.status],
        record.record_id,
    )


def _validate_time(t: float) -> None:
    if isinstance(t, bool) or not isfinite(t) or t < 0:
        raise ValueError("simulation time must be finite and nonnegative")


class SiteStatusLedger:
    """Reduce confirmed landing history without silently reopening expired sites.

    The highest-authority, newest applicable record remains the winner after its
    expiry, but yields unknown. A newer confirmation from equal/higher authority
    is required to replace it. Future reports/effects and unconfirmed records have
    no current authority. Queries may run at any nonnegative time for replay.

    Version increments for each unique history insertion and for a queried fact
    transition caused by time (including effective/report boundaries and expiry).
    Refresh after insertion does not double-count that insertion. Repeated reads,
    identical updates and rejected updates leave version unchanged.
    """

    def __init__(self, site_ids: Iterable[str], *, profile_id: str = "generic_evtol") -> None:
        if isinstance(site_ids, str):
            raise ValueError("site_ids must be an iterable of site IDs, not a string")
        ids = tuple(sorted(set(site_ids)))
        if not ids or any(not isinstance(site, str) or not site.strip() for site in ids):
            raise ValueError("a nonempty site ID allowlist is required")
        if not profile_id.strip():
            raise ValueError("profile_id is required")
        self._site_ids = ids
        self._profile_id = profile_id
        self._records: dict[str, SiteAvailability] = {}
        self._version = 0
        self._last_signature: tuple[tuple[str, str, str | None], ...] | None = None

    @property
    def version(self) -> int:
        return self._version

    def update(self, record: SiteAvailability) -> None:
        """Append a validated fact; history cannot be overwritten in place."""
        self.update_many((record,))

    def update_many(self, records: Iterable[SiteAvailability]) -> None:
        """Reject the complete batch before mutating history if any identity conflicts."""
        pending: dict[str, SiteAvailability] = {}
        for record in records:
            if record.site_id not in self._site_ids:
                raise ValueError(f"unsupported site ID: {record.site_id}")
            existing = pending.get(record.record_id, self._records.get(record.record_id))
            if existing is not None and existing != record:
                raise ValueError("record_id already exists with different content")
            if record.record_id not in self._records:
                pending[record.record_id] = record
        if len(self._records) + len(pending) > 512:
            raise ValueError("Site fact history capacity reached")
        if pending:
            self._records.update(pending)
            self._version += len(pending)
            self._last_signature = None

    def _reduce(
        self, t: float, *, reported_by: float | None = None
    ) -> tuple[tuple[str, str, SiteAvailability | None], ...]:
        _validate_time(t)
        known_at = t if reported_by is None else reported_by
        _validate_time(known_at)
        facts: list[tuple[str, str, SiteAvailability | None]] = []
        for site in self._site_ids:
            candidates = (
                record
                for record in self._records.values()
                if record.site_id == site
                and record.capability == "landing"
                and record.confirmed
                and self._profile_id in record.compatible_profiles
                and record.reported_at <= known_at
                and record.effective_at <= t
            )
            winner = max(candidates, key=_priority, default=None)
            status = winner.status if winner is not None and t < winner.expires_at else "unknown"
            # Expired records suppress stale readiness but are not current evidence.
            active = winner if winner is not None and t < winner.expires_at else None
            facts.append((site, status, active))
        return tuple(facts)

    def _facts(self, t: float) -> tuple[tuple[str, str, SiteAvailability | None], ...]:
        facts = self._reduce(t)
        signature = tuple(
            (site, status, record.record_id if record else None) for site, status, record in facts
        )
        if self._last_signature is not None and signature != self._last_signature:
            self._version += 1
        self._last_signature = signature
        return tuple(facts)

    def projected_statuses(self, t: float, *, known_at: float) -> dict[str, str]:
        """Forecast from already reported facts without changing the current revision."""
        return {site: status for site, status, _ in self._reduce(t, reported_by=known_at)}

    def statuses(self, t: float) -> dict[str, str]:
        """Return an independent landing-status map, including unknown sites."""
        return {site: status for site, status, _ in self._facts(t)}

    def evidence(self, t: float) -> tuple[Evidence, ...]:
        """Expose only current winning confirmed facts with explicit provenance."""
        return tuple(
            Evidence(
                id=record.record_id,
                text=json.dumps(
                    {
                        "site_id": site,
                        "status": status,
                        "capability": "landing",
                        "profile_id": self._profile_id,
                        "source": record.source,
                        "provenance": record.provenance,
                        "synthetic": record.synthetic,
                        "confirmed": record.confirmed,
                        "source_authority": record.source_authority,
                        "reported_at": record.reported_at,
                        "effective_at": record.effective_at,
                        "expires_at": record.expires_at,
                    },
                    sort_keys=True,
                ),
            )
            for site, status, record in self._facts(t)
            if record is not None
        )
