from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from backend.api.routes import build_router
from backend.api.traffic import AdsbTraffic, build_traffic_router
from backend.api.ws import build_socket_router
from backend.runner.manager import RunManager
from backend.runner.scenarios import ScenarioCatalog

ROOT = Path(__file__).resolve().parents[1]


def build_app(
    data_dir: Path = ROOT / "data",
    runs_dir: Path = ROOT / "runs",
    *,
    manager: RunManager | None = None,
    traffic: AdsbTraffic | None = None,
) -> FastAPI:
    manager = manager or RunManager(
        ScenarioCatalog(data_dir / "scenarios" / "scenarios.yaml"), data_dir, runs_dir
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            await manager.close()

    traffic = traffic or AdsbTraffic()
    app = FastAPI(title="AeroGuard Simulation", lifespan=lifespan)
    app.include_router(build_router(manager, traffic))
    app.include_router(build_socket_router(manager))
    app.include_router(build_traffic_router(traffic))
    return app


app = build_app()
