from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

Message = dict[str, Any]


class RunLogger:
    """Bounded journal with coalesced, atomic checkpoints off the live event loop.

    One worker owns the staging file; close drains that worker rather than racing
    a separate final save. Instances are confined to one event loop. Synchronous
    emit callers buffer until an emit in a running loop, or until close().
    """

    def __init__(self, path: Path, *, max_messages: int = 20000) -> None:
        if max_messages < 1:
            raise ValueError("max_messages must be positive")
        self.path = path
        self._max_messages = max_messages
        self.messages: list[Message] = []
        self._updated = asyncio.Event()
        self._dirty = asyncio.Event()
        self._closed = False
        self._writer: asyncio.Task[None] | None = None
        self._write_error: Exception | None = None
        self._persisted = 0
        self._checkpoint_count = 0
        self._checkpoint_t: float | None = None

    def emit(self, type_: str, t: float, data: Message) -> None:
        if self._closed:
            raise RuntimeError("Run journal is closed")
        if len(self.messages) >= self._max_messages:
            raise RuntimeError("Run journal message capacity reached")
        self.messages.append({"type": type_, "t": t, "data": data})
        self._updated.set()
        self._start_writer()
        if self._checkpoint_t is None:
            self._checkpoint_t = t
        if len(self.messages) - self._checkpoint_count >= 10 or t - self._checkpoint_t >= 1:
            self._checkpoint_count = len(self.messages)
            self._checkpoint_t = t
            self._dirty.set()

    async def close(self) -> None:
        self._closed = True
        self._updated.set()
        self._start_writer()
        self._dirty.set()
        # Shield the sole disk owner: cancellation must not leave a thread writing
        # while a second close attempts a final rename. A later close can rejoin it.
        if self._writer is not None:
            await asyncio.shield(self._writer)
        if self._write_error is not None:
            raise self._write_error

    def _start_writer(self) -> None:
        if self._writer is not None:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._writer = loop.create_task(self._write_loop(), name="run-journal-writer")

    async def _write_loop(self) -> None:
        try:
            while True:
                await self._dirty.wait()
                self._dirty.clear()
                end = len(self.messages)
                if end > self._persisted or (self._closed and not self._persisted):
                    batch = self.messages[self._persisted : end]
                    await asyncio.to_thread(self._save, batch, self._persisted > 0)
                    self._persisted = end
                if self._closed and self._persisted == len(self.messages):
                    return
        except Exception as error:
            # Retrieve failures here so active simulation and task teardown remain
            # quiet; close reports the original error to the runner's lifecycle.
            self._write_error = error

    def _save(self, batch: list[Message], append: bool) -> None:
        """Serialize only new records; copy old bytes and atomically publish a batch."""
        payload = "".join(json.dumps(message, allow_nan=False) + "\n" for message in batch)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        staging = self.path.with_suffix(".tmp")
        try:
            with staging.open("wb") as target:
                if append:
                    with self.path.open("rb") as source:
                        shutil.copyfileobj(source, target)
                target.write(payload.encode("utf-8"))
                target.flush()
                os.fsync(target.fileno())
            staging.replace(self.path)
        finally:
            staging.unlink(missing_ok=True)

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
        messages: list[Message] = []
        with path.open("rb") as journal:
            for line in journal:
                # Only a non-newline-terminated final record can be truncated.
                final = not line.endswith(b"\n")
                try:
                    text = line.decode("utf-8")
                except UnicodeDecodeError as error:
                    if final and error.reason == "unexpected end of data":
                        break
                    raise
                try:
                    message = json.loads(text)
                except json.JSONDecodeError as error:
                    tail = text[error.pos :].strip()
                    incomplete = (
                        error.pos >= len(text.rstrip())
                        or error.msg.startswith("Unterminated string")
                        or (
                            error.msg == "Expecting value"
                            and bool(tail)
                            and (
                                tail == "-"
                                or any(word.startswith(tail) for word in ("true", "false", "null"))
                            )
                        )
                        or (
                            error.msg == "Expecting ',' delimiter"
                            and error.pos > 0
                            and text[error.pos - 1].isdigit()
                            and tail in (".", "e", "E", "e+", "e-", "E+", "E-")
                        )
                        or (
                            error.msg == "Invalid \\uXXXX escape"
                            and re.fullmatch(r"u[0-9a-fA-F]{0,3}", tail) is not None
                        )
                    )
                    if final and incomplete:
                        break
                    raise
                # Legacy proposals contain unchecked model text and IDs.
                if (
                    message["type"] != "proposal"
                    or message["data"].get("explanation_source") == "validator"
                ):
                    messages.append(message)
        return messages
