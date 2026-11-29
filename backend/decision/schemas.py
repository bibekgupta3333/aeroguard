from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.planner import CandidatePlan
from backend.sim.aircraft import AircraftState

Decision = Literal["SELECT_PLAN", "DEFER_TO_FALLBACK", "CONTINUE_LOST_COMMS_POLICY"]
NonEmpty = Annotated[str, Field(min_length=1)]
MAX_PROPOSAL_CHARS = 4096


# ---------- pure functions ----------


def proposal_rationale(decision: Decision) -> str:
    return {
        "SELECT_PLAN": "Recovery requested.",
        "DEFER_TO_FALLBACK": "Deferred to fallback.",
        "CONTINUE_LOST_COMMS_POLICY": "Lost communications policy.",
    }[decision]


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON field: {key}")
        result[key] = value
    return result


class Proposal(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    decision: Decision
    plan_id: NonEmpty | None
    state_version: int = Field(ge=0)
    evidence_ids: tuple[NonEmpty, ...]
    rationale: NonEmpty

    @model_validator(mode="after")
    def fields_match_decision(self) -> Self:
        if (self.decision == "SELECT_PLAN") != (self.plan_id is not None):
            raise ValueError("plan_id must be supplied only for SELECT_PLAN")
        if self.rationale != proposal_rationale(self.decision):
            raise ValueError("rationale must match the selected decision")
        return self

    @classmethod
    def parse(cls, raw: str) -> Self:
        if len(raw) > MAX_PROPOSAL_CHARS:
            raise ValueError("proposal exceeds the wire size limit")
        try:
            # Pydantic validates JSON types but otherwise accepts repeated object keys.
            json.loads(raw, object_pairs_hook=unique_object)
            return cls.model_validate_json(raw)
        except RecursionError as error:
            raise ValueError("proposal exceeds the decoder nesting limit") from error


@dataclass(frozen=True)
class Evidence:
    id: str
    text: str


@dataclass(frozen=True)
class DecisionRequest:
    state_version: int
    t: float
    aircraft: AircraftState
    pilot_status: str
    atc_status: str
    notices: tuple[Evidence, ...]
    candidate_plans: tuple[CandidatePlan, ...]
    site_status: Mapping[str, str]
    reserve_pct: float

    def __post_init__(self) -> None:
        object.__setattr__(self, "notices", tuple(self.notices))
        object.__setattr__(self, "candidate_plans", tuple(self.candidate_plans))
        object.__setattr__(self, "site_status", MappingProxyType(dict(self.site_status)))


@dataclass(frozen=True)
class DecisionAttempt:
    proposal_json: str | None = None
    procedures: tuple[Evidence, ...] = ()
    latency_ms: float = 0.0
    error: str | None = None


class Action(StrEnum):
    SELECT_PLAN = "SELECT_PLAN"
    CONTINUE_LOST_COMMS_POLICY = "CONTINUE_LOST_COMMS_POLICY"
    CONTINUE_CURRENT_MISSION = "CONTINUE_CURRENT_MISSION"
    LOITER = "LOITER"


@dataclass(frozen=True)
class MissionChoice:
    action: Action
    plan: CandidatePlan | None = None
    squawk: str | None = None


@dataclass(frozen=True)
class ValidationResult:
    accepted: bool
    reason: str
    proposal: Proposal | None = None
    choice: MissionChoice | None = None


@dataclass(frozen=True)
class DecisionOutcome:
    validation: ValidationResult
    choice: MissionChoice

    @property
    def used_fallback(self) -> bool:
        return not self.validation.accepted
