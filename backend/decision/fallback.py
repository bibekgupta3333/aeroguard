from __future__ import annotations

from math import isfinite

from backend.planner import CandidatePlan

from .schemas import Action, DecisionRequest, MissionChoice

# ---------- pure functions ----------


def can_take_over(request: DecisionRequest) -> bool:
    return request.pilot_status.upper() == "UNRESPONSIVE"


def can_continue_lost_comms(request: DecisionRequest) -> bool:
    return request.pilot_status.upper() == "RESPONSIVE" and request.atc_status.upper() == "LOST"


def meets_reserve(plan: CandidatePlan, reserve_pct: float) -> bool:
    return (
        plan.reachable is True
        and isfinite(plan.energy_end_pct)
        and plan.energy_end_pct >= reserve_pct
    )


def site_is_ready(request: DecisionRequest, site_id: str) -> bool:
    return request.site_status.get(site_id, "UNKNOWN").upper() in {"READY", "CONFIRMED_READY"}


def plan_order(plan: CandidatePlan) -> tuple[float, str]:
    # The planner uses the same cruise speed for each site, so route ETA orders distance.
    return plan.eta_s, plan.plan_id


class FallbackPolicy:
    def choose(self, latest: DecisionRequest) -> MissionChoice:
        if can_continue_lost_comms(latest):
            return MissionChoice(Action.CONTINUE_LOST_COMMS_POLICY)
        if not can_take_over(latest):
            return MissionChoice(Action.CONTINUE_CURRENT_MISSION)

        eligible = (
            plan
            for plan in latest.candidate_plans
            if meets_reserve(plan, latest.reserve_pct) and site_is_ready(latest, plan.site)
        )
        plan = min(eligible, key=plan_order, default=None)
        if plan is None:
            return MissionChoice(Action.LOITER, squawk="7700")
        return MissionChoice(Action.SELECT_PLAN, plan=plan)
