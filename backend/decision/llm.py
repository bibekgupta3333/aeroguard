from __future__ import annotations

import asyncio
from typing import Protocol

import httpx

from .fallback import can_continue_lost_comms, can_take_over, meets_reserve, site_is_ready
from .prompt import PromptBuilder
from .schemas import (
    Decision,
    DecisionAttempt,
    DecisionRequest,
    Evidence,
    Proposal,
    proposal_rationale,
)

# ---------- pure functions ----------


def output_schema(request: DecisionRequest, procedures: tuple[Evidence, ...]) -> dict:
    """Constrain tokens to snapshot IDs. The validator still checks the latest facts."""
    schema = Proposal.model_json_schema()
    properties = schema["properties"]
    eligible = [
        plan.plan_id
        for plan in request.candidate_plans
        if meets_reserve(plan, request.reserve_pct) and site_is_ready(request, plan.site)
    ]
    properties["state_version"] = {"enum": [request.state_version]}
    properties["plan_id"] = {"enum": [*eligible, None]}
    ids = sorted({item.id for item in (*request.notices, *procedures)})
    properties["evidence_ids"] = (
        {"type": "array", "items": {"enum": ids}, "maxItems": 4}
        if ids
        else {"type": "array", "maxItems": 0}
    )
    branches: list[tuple[Decision, list[str | None]]] = [("DEFER_TO_FALLBACK", [None])]
    if eligible and can_take_over(request):
        branches.insert(0, ("SELECT_PLAN", list(eligible)))
    if can_continue_lost_comms(request):
        branches.insert(0, ("CONTINUE_LOST_COMMS_POLICY", [None]))
    schema["anyOf"] = [
        {
            "type": "object",
            "additionalProperties": False,
            "required": schema["required"],
            "properties": {
                **properties,
                "decision": {"const": decision},
                "plan_id": {"enum": plans},
                "rationale": {"const": proposal_rationale(decision)},
            },
        }
        for decision, plans in branches
    ]
    return schema


class Decider(Protocol):
    async def decide(self, request: DecisionRequest) -> DecisionAttempt: ...


class OllamaDecider:
    def __init__(
        self,
        prompt_builder: PromptBuilder,
        *,
        model: str = "gemma3:1b",
        base_url: str = "http://127.0.0.1:11434",
        deadline_s: float = 3.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._prompt_builder = prompt_builder
        self._model = model
        self._url = f"{base_url.rstrip('/')}/api/chat"
        self._deadline_s = deadline_s
        self._transport = transport

    async def decide(self, request: DecisionRequest) -> DecisionAttempt:
        loop = asyncio.get_running_loop()
        started = loop.time()
        deadline = started + self._deadline_s
        procedures: tuple[Evidence, ...] = ()
        raw = None
        error = None
        try:
            async with (
                asyncio.timeout_at(deadline),
                httpx.AsyncClient(
                    transport=self._transport, trust_env=False, timeout=None
                ) as client,
            ):
                prompt = await asyncio.to_thread(self._prompt_builder.build, request)
                procedures = prompt.procedures
                response = await client.post(
                    self._url,
                    json={
                        "model": self._model,
                        "messages": prompt.messages(),
                        "format": output_schema(request, procedures),
                        "stream": False,
                        "options": {"temperature": 0, "num_predict": 200},
                    },
                )
                response.raise_for_status()
                content = response.json()["message"]["content"]
                if not isinstance(content, str):
                    raise ValueError("message content must be text")
                raw = content
        except TimeoutError:
            error = "deadline_exceeded"
        except httpx.HTTPError:
            error = "ollama_unavailable"
        except (KeyError, RecursionError, TypeError, ValueError):
            error = "invalid_ollama_response"

        finished = loop.time()
        if finished >= deadline:
            raw = None
            error = "deadline_exceeded"
        return DecisionAttempt(raw, procedures, (finished - started) * 1000, error)
