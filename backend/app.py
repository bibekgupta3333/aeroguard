from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.api.notices import build_notice_router
from backend.api.routes import build_router
from backend.api.sessions import AccessError, RunAccessRegistry
from backend.api.traffic import AdsbTraffic, build_traffic_router
from backend.api.ws import build_socket_router
from backend.decision.notices import NoticeInterpreter, build_notice_interpreter
from backend.runner.manager import RunManager
from backend.runner.scenarios import ScenarioCatalog

ROOT = Path(__file__).resolve().parents[1]


def build_app(
    data_dir: Path = ROOT / "data",
    runs_dir: Path = ROOT / "runs",
    *,
    manager: RunManager | None = None,
    traffic: AdsbTraffic | None = None,
    notice_interpreter: NoticeInterpreter | None = None,
    access: RunAccessRegistry | None = None,
    public_legacy_run_ids: frozenset[str] = frozenset(),
) -> FastAPI:
    access = access or RunAccessRegistry()
    manager = manager or RunManager(
        ScenarioCatalog(data_dir / "scenarios" / "scenarios.yaml"), data_dir, runs_dir
    )

    manager.add_finished_callback(access.finish)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            await manager.close()

    traffic = traffic or AdsbTraffic()
    app = FastAPI(title="AeroGuard Simulation", lifespan=lifespan)

    @app.exception_handler(AccessError)
    async def access_error(_: object, error: AccessError) -> JSONResponse:
        return JSONResponse(status_code=error.status_code, content={"detail": error.detail})

    @app.get("/health")
    @app.get("/api/health")
    async def health() -> dict:
        return {"status": "ok", "prototype": True, "available_modes": manager.modes}

    @app.get("/api/readiness")
    async def readiness() -> JSONResponse:
        if manager.llm_provider == "openrouter":
            ready = bool(manager.openrouter_api_key)
            return JSONResponse(
                status_code=200 if ready else 503,
                content={
                    "status": "ready" if ready else "api_key_missing",
                    "provider": "openrouter",
                },
            )
        try:
            async with (
                asyncio.timeout(1.5),
                httpx.AsyncClient(timeout=None, trust_env=False) as client,
            ):
                response = await client.get(f"{manager.ollama_url.rstrip('/')}/api/tags")
                response.raise_for_status()
                models = response.json()["models"]
                ready = isinstance(models, list) and any(
                    isinstance(model, dict) and model.get("name") == "gemma3:1b" for model in models
                )
        except (TimeoutError, httpx.HTTPError, KeyError, TypeError, ValueError):
            ready = False
        return JSONResponse(
            status_code=200 if ready else 503,
            content={"status": "ready" if ready else "model_unavailable", "provider": "ollama"},
        )

    app.include_router(
        build_router(manager, traffic, access=access, public_legacy_run_ids=public_legacy_run_ids)
    )
    app.include_router(build_socket_router(manager, access=access))
    app.include_router(build_traffic_router(traffic))
    resolved_interpreter = notice_interpreter or (
        build_notice_interpreter(
            provider="openrouter",
            model=manager.openrouter_model,
            base_url=manager.openrouter_base_url,
            api_key=manager.openrouter_api_key,
        )
        if manager.llm_provider == "openrouter"
        else build_notice_interpreter(provider="ollama", base_url=manager.ollama_url)
    )
    notice_model_version = (
        manager.openrouter_model if manager.llm_provider == "openrouter" else "gemma3:1b"
    )
    app.include_router(
        build_notice_router(
            manager,
            resolved_interpreter,
            access=access,
            model_version=notice_model_version,
        )
    )
    static_dir = ROOT / "frontend" / "dist"
    if static_dir.is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="frontend")
    return app


app = build_app()
