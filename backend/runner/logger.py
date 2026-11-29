from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

Message = dict[str, Any]


class RunLogger:
    """Append-only journal. Replay and live subscribers use the same event sequence."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.messages: list[Message] = []
        self._updated = asyncio.Event()
        self._closed = False

    def emit(self, type_: str, t: float, data: Message) -> None:
        if self._closed:
            raise RuntimeError("Run journal is closed")
        self.messages.append({"type": type_, "t": t, "data": data})
        self._updated.set()

    async def close(self) -> None:
        self._closed = True
        self._updated.set()
        # Do disk I/O off the live loop, after the full sequence is available.
        payload = "\n".join(json.dumps(m, allow_nan=False) for m in self.messages) + "\n"
        await asyncio.to_thread(self._save, payload)

    def _save(self, payload: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        staging = self.path.with_suffix(".tmp")
        staging.write_text(payload, encoding="utf-8")
        staging.replace(self.path)

    async def stream(self) -> AsyncIterator[Message]:
        offset = 0
        while True:
            while offset < len(self.messages):
                message = self.messages[offset]
                offset += 1
                yield message
            if self._closed:
                return
            self._updated.clear()
            await self._updated.wait()

    @classmethod
    def read(cls, path: Path) -> list[Message]:
        with path.open(encoding="utf-8") as journal:
            messages = (json.loads(line) for line in journal)
            # Legacy proposals contain unchecked model text and IDs. Keep their validated
            # actions, telemetry and rejection records available for replay.
            return [
                message
                for message in messages
                if message["type"] != "proposal"
                or message["data"].get("explanation_source") == "validator"
            ]
