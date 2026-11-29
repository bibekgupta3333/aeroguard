from __future__ import annotations

from time import perf_counter

from .fallback import FallbackPolicy
from .schemas import Action, Decision, DecisionAttempt, DecisionRequest, Proposal


class RuleDecider:
    def __init__(self, fallback: FallbackPolicy) -> None:
        self._fallback = fallback

    async def decide(self, request: DecisionRequest) -> DecisionAttempt:
        started = perf_counter()
        choice = self._fallback.choose(request)
        decision: Decision
        plan_id = None
        if choice.plan is not None:
            decision = "SELECT_PLAN"
            plan_id = choice.plan.plan_id
            rationale = "Nearest confirmed site within reach and reserve."
        elif choice.action == Action.CONTINUE_LOST_COMMS_POLICY:
            decision = "CONTINUE_LOST_COMMS_POLICY"
            rationale = "Pilot is responsive and ATC communications are lost."
        else:
            decision = "DEFER_TO_FALLBACK"
            rationale = "No qualifying recovery selection."
        proposal = Proposal(
            decision=decision,
            plan_id=plan_id,
            state_version=request.state_version,
            evidence_ids=(),
            rationale=rationale,
        )
        return DecisionAttempt(
            proposal_json=proposal.model_dump_json(), latency_ms=(perf_counter() - started) * 1000
        )
