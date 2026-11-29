from __future__ import annotations

from .fallback import can_continue_lost_comms, can_take_over, meets_reserve, site_is_ready
from .schemas import (
    Action,
    DecisionAttempt,
    DecisionRequest,
    MissionChoice,
    Proposal,
    ValidationResult,
)

# ---------- pure functions ----------


def explain_validation(result: ValidationResult, latest: DecisionRequest) -> str:
    """Present the validator's facts in place of model-generated prose."""
    if result.reason == "deferred":
        return "The proposal deferred. The deterministic fallback resolves the current state."
    if not result.accepted or result.choice is None:
        return "The proposal did not pass validation."
    plan = result.choice.plan
    if plan is not None:
        return (
            f"{plan.site} is confirmed ready. Projected arrival battery is "
            f"{plan.energy_end_pct:.1f}% with a {latest.reserve_pct:g}% reserve."
        )
    return "The pilot is responsive and ATC communications are lost."


class Validator:
    def validate(
        self, request: DecisionRequest, latest: DecisionRequest, attempt: DecisionAttempt
    ) -> ValidationResult:
        if attempt.error is not None:
            return ValidationResult(False, attempt.error)
        if attempt.proposal_json is None:
            return ValidationResult(False, "missing_proposal")
        try:
            proposal = Proposal.parse(attempt.proposal_json)
        except ValueError:
            return ValidationResult(False, "invalid_proposal")

        if proposal.state_version != request.state_version:
            return ValidationResult(False, "state_version_mismatch", proposal)
        if not 0 <= latest.state_version - proposal.state_version <= 2:
            return ValidationResult(False, "stale_state_version", proposal)

        plan = None
        if proposal.decision == "SELECT_PLAN":
            offered = next(
                (p for p in request.candidate_plans if p.plan_id == proposal.plan_id), None
            )
            if offered is None:
                return ValidationResult(False, "unknown_plan", proposal)
            plan = next(
                (
                    p
                    for p in latest.candidate_plans
                    if p.plan_id == offered.plan_id and p.site == offered.site
                ),
                None,
            )
            if plan is None or not meets_reserve(plan, latest.reserve_pct):
                return ValidationResult(False, "unreachable_or_below_reserve", proposal)
            if not site_is_ready(latest, plan.site):
                return ValidationResult(False, "site_not_ready", proposal)

        evidence_ids = {e.id for e in (*request.notices, *attempt.procedures)}
        if not evidence_ids.issuperset(proposal.evidence_ids):
            return ValidationResult(False, "unknown_evidence", proposal)

        if plan is not None and can_take_over(request) and can_take_over(latest):
            return ValidationResult(
                True, "accepted", proposal, MissionChoice(Action.SELECT_PLAN, plan=plan)
            )
        if (
            proposal.decision == "CONTINUE_LOST_COMMS_POLICY"
            and can_continue_lost_comms(request)
            and can_continue_lost_comms(latest)
        ):
            return ValidationResult(
                True, "accepted", proposal, MissionChoice(Action.CONTINUE_LOST_COMMS_POLICY)
            )
        reason = "deferred" if proposal.decision == "DEFER_TO_FALLBACK" else "invalid_pilot_or_atc"
        return ValidationResult(False, reason, proposal)
