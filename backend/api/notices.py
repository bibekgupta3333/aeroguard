"""Run-scoped interpretation previews and explicit confirmation of simulated facts."""

from __future__ import annotations

import asyncio
import json
from collections import OrderedDict
from dataclasses import dataclass
from time import monotonic
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from backend.api.sessions import AccessError, RunAccessRegistry
from backend.decision.notices import (
    NoticeFact,
    NoticeInput,
    NoticeInterpretation,
    NoticeInterpreter,
)
from backend.runner.manager import RunManager
from backend.runner.runner import ScenarioRunner
from backend.runner.site_status import SiteAvailability


class ConfirmNotice(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmed: bool = Field(strict=True)
    facts: list[NoticeFact] = Field(min_length=1, max_length=8)


@dataclass(frozen=True)
class NoticePreview:
    run_id: str
    interpretation: NoticeInterpretation
    created_at: float


class NoticePreviewStore:
    def __init__(self) -> None:
        self._items: OrderedDict[str, NoticePreview] = OrderedDict()

    def add(self, run_id: str, interpretation: NoticeInterpretation) -> str:
        identifier = uuid4().hex
        self._items[identifier] = NoticePreview(run_id, interpretation, monotonic())
        while len(self._items) > 128:
            self._items.popitem(last=False)
        matching = [key for key, item in self._items.items() if item.run_id == run_id]
        for key in matching[:-20]:
            del self._items[key]
        return identifier

    def require(self, run_id: str, identifier: str) -> NoticePreview:
        item = self._items.get(identifier)
        if item is None or item.run_id != run_id or monotonic() - item.created_at > 120:
            raise ValueError("Notice preview expired or not found; interpret again")
        return item

    def consume(self, identifier: str) -> None:
        self._items.pop(identifier, None)


# ---------- pure functions ----------


def confirmed_records(
    runner: ScenarioRunner, preview_id: str, preview: NoticePreview, facts: list[NoticeFact]
) -> tuple[SiteAvailability, ...]:
    records = []
    for index, fact in enumerate(facts):
        if fact.site_id not in runner.catalog.sites:
            raise ValueError("Unknown simulated site")
        if fact.source_span not in preview.interpretation.notice.text:
            raise ValueError("Source span must exactly match the original notice")
        if fact.effective_at_utc is None or fact.expires_at_utc is None:
            raise ValueError("Confirm explicit effective and expiry UTC times")
        effective = max(0.0, runner.utc_to_simulation_time(fact.effective_at_utc))
        expiry = min(800.1, runner.utc_to_simulation_time(fact.expires_at_utc))
        if expiry <= runner.simulation_time or expiry <= effective:
            raise ValueError("Notice is expired or has no usable validity window")
        records.append(
            SiteAvailability(
                record_id=f"notice_{preview_id}_{index}",
                site_id=fact.site_id,
                status=fact.status,
                capability=fact.capability,
                source="operator_confirmed_synthetic_notice",
                confirmed=True,
                synthetic=True,
                source_authority=1,
                reported_at=runner.simulation_time,
                effective_at=effective,
                expires_at=expiry,
                provenance=json.dumps(
                    {
                        "notice": preview.interpretation.notice.model_dump(mode="json"),
                        "confirmed_fact": fact.model_dump(mode="json"),
                        "confirmation": "operator_confirmed_simulation_fact",
                    },
                    sort_keys=True,
                ),
            )
        )
    return tuple(records)


def build_notice_router(
    manager: RunManager,
    interpreter: NoticeInterpreter,
    *,
    access: RunAccessRegistry | None = None,
    model_version: str = "gemma3:1b",
) -> APIRouter:
    router = APIRouter(prefix="/api/runs")
    previews = NoticePreviewStore()
    slots = asyncio.Semaphore(2)

    def require_active(run_id: str, request: Request) -> ScenarioRunner:
        if access is not None:
            try:
                access.require_owner(access.get_session_id(request), run_id)
            except AccessError as error:
                raise HTTPException(error.status_code, error.detail) from error
        runner = manager.runs.get(run_id)
        if runner is None:
            raise HTTPException(404, "Unknown run")
        if runner.summary or runner.stopping or run_id not in manager.tasks:
            raise HTTPException(409, "Run has ended")
        if runner.initialization is None:
            raise HTTPException(422, "Written notices require an independent simulated fork")
        return runner

    @router.post("/{run_id}/notices/preview")
    async def preview_notice(run_id: str, notice: NoticeInput, request: Request) -> dict:
        runner = require_active(run_id, request)
        if slots.locked():
            raise HTTPException(429, "Notice interpretation capacity reached")
        async with slots:
            interpretation = await interpreter.interpret(
                notice, tuple(runner.catalog.sites), runner.scenario_utc
            )
        require_active(run_id, request)
        identifier = previews.add(run_id, interpretation)
        return {
            "preview_id": identifier,
            "notice": notice.model_dump(mode="json"),
            "interpretation": interpretation.model_dump(mode="json"),
            "scenario_utc": interpretation.scenario_utc.isoformat(),
            "requires_confirmation": True,
            "model_version": model_version,
        }

    @router.post("/{run_id}/notices/{preview_id}/confirm")
    async def confirm_notice(
        run_id: str,
        preview_id: str,
        confirmation: ConfirmNotice,
        request: Request,
    ) -> dict:
        runner = require_active(run_id, request)
        if confirmation.confirmed is not True:
            raise HTTPException(422, "Explicit confirmation is required")
        try:
            preview = previews.require(run_id, preview_id)
            records = confirmed_records(runner, preview_id, preview, confirmation.facts)
            runner.apply_site_records(records)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        previews.consume(preview_id)
        return {"applied": [record.model_dump(mode="json") for record in records]}

    return router
