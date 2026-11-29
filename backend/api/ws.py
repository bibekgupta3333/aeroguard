from __future__ import annotations

from anyio import create_task_group
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from backend.runner.manager import RunManager


def build_socket_router(manager: RunManager) -> APIRouter:
    router = APIRouter()

    @router.websocket("/ws/run/{run_id}")
    async def run_stream(socket: WebSocket, run_id: str) -> None:
        runner = manager.runs.get(run_id)
        if runner is None:
            await socket.close(code=1008, reason="Unknown run")
            return
        await socket.accept()

        async def send() -> None:
            async for message in runner.logger.stream():
                await socket.send_json(message)

        async def watch_disconnect() -> None:
            while (await socket.receive())["type"] != "websocket.disconnect":
                pass

        async with create_task_group() as group:

            async def stream_run() -> None:
                try:
                    await send()
                    await socket.close()
                except WebSocketDisconnect:
                    pass
                finally:
                    group.cancel_scope.cancel()

            group.start_soon(stream_run)
            await watch_disconnect()
            group.cancel_scope.cancel()

    return router
