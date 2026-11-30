"""Crash-readable journal checkpoints without blocking simulation or live streams."""

from __future__ import annotations

import asyncio
import json
import threading
from pathlib import Path

import pytest

from backend.runner.logger import Message, RunLogger


async def checkpointed(logger: RunLogger, count: int) -> None:
    async with asyncio.timeout(3):
        while logger._persisted < count:
            if logger._write_error is not None:
                raise logger._write_error
            await asyncio.sleep(0.001)


def test_open_journal_is_readable_at_both_checkpoint_thresholds(tmp_path: Path) -> None:
    """TC-JOURNAL01: checkpoints survive interruption before close or run_end."""

    async def exercise() -> None:
        logger = RunLogger(tmp_path / "open.jsonl")
        try:
            for index in range(10):
                logger.emit("state", index / 100, {"index": index})
            await checkpointed(logger, 10)
            assert RunLogger.read(logger.path) == logger.messages
            logger.emit("event", 1.1, {"kind": "pilot_unresponsive"})
            await checkpointed(logger, 11)
            rows = RunLogger.read(logger.path)
            assert rows == logger.messages
            assert all(row["type"] != "run_end" for row in rows)
            assert not logger._closed
        finally:
            await logger.close()

    asyncio.run(exercise())


def test_close_flushes_once_without_duplicates(tmp_path: Path) -> None:
    """TC-JOURNAL02: close joins the writer and appends each completion record exactly once."""

    async def exercise() -> None:
        logger = RunLogger(tmp_path / "complete.jsonl")
        try:
            for index in range(10):
                logger.emit("state", index / 10, {"index": index})
            await checkpointed(logger, 10)
            logger.emit("state", 1, {"index": 10})
            logger.emit("run_end", 1, {"outcome": "landed"})
            await asyncio.gather(logger.close(), logger.close())
            await logger.close()
            assert RunLogger.read(logger.path) == logger.messages
            assert len(logger.path.read_text().splitlines()) == 12
            assert logger._writer is not None and logger._writer.done()
            assert not logger.path.with_suffix(".tmp").exists()
        finally:
            await logger.close()

    asyncio.run(exercise())


@pytest.mark.parametrize(
    "tail",
    [
        b'{"type":',
        b'{"type":"sta',
        b'{"data": tru',
        b'{"data":"\xe2\x82',
        b'{"t": -',
        b'{"t": 1.',
        b'{"t": 1e-',
        b'{"type":"\\u12',
    ],
)
def test_read_tolerates_only_truncated_final_record(tmp_path: Path, tail: bytes) -> None:
    """TC-JOURNAL03: retain complete records when the final JSON/UTF-8 record is interrupted."""
    path = tmp_path / "partial.jsonl"
    row = {"type": "state", "t": 0, "data": {}}
    prefix = (json.dumps(row) + "\n").encode()
    path.write_bytes(prefix + tail)
    assert RunLogger.read(path) == [row]
    path.write_bytes(prefix + tail + b"\n")
    with pytest.raises((json.JSONDecodeError, UnicodeDecodeError)):
        RunLogger.read(path)
    path.write_bytes(tail + b"\n" + prefix)
    with pytest.raises((json.JSONDecodeError, UnicodeDecodeError)):
        RunLogger.read(path)


@pytest.mark.parametrize(
    "tail", [b"garbage", b'{"type":oops}', b'{"type": "bad\\q"}', b"1 t", b'{"t":1 e']
)
def test_read_rejects_malformed_unterminated_final_record(tmp_path: Path, tail: bytes) -> None:
    """TC-JOURNAL04: a missing newline does not excuse a corrupt complete final record."""
    path = tmp_path / "corrupt.jsonl"
    path.write_bytes(tail)
    with pytest.raises(json.JSONDecodeError):
        RunLogger.read(path)


def test_synchronous_emit_and_empty_close(tmp_path: Path) -> None:
    """TC-JOURNAL05: emit outside an event loop performs no I/O; close lazily flushes."""
    logger = RunLogger(tmp_path / "lazy" / "journal.jsonl")
    logger.emit("event", 0, {"kind": "start"})
    assert logger._writer is None
    assert not logger.path.parent.exists()
    asyncio.run(logger.close())
    assert RunLogger.read(logger.path) == logger.messages
    empty = RunLogger(tmp_path / "empty.jsonl")
    asyncio.run(empty.close())
    assert RunLogger.read(empty.path) == []


def test_slow_disk_keeps_heartbeat_and_stream_live(tmp_path: Path) -> None:
    """TC-JOURNAL06: a blocked disk worker cannot block telemetry, emit or the heartbeat."""

    class SlowLogger(RunLogger):
        def _save(self, batch: list[Message], append: bool) -> None:
            entered.set()
            if not proceed.wait(timeout=3):
                raise TimeoutError("test disk gate timed out")
            super()._save(batch, append)

    entered, proceed = threading.Event(), threading.Event()

    async def exercise() -> None:
        logger = SlowLogger(tmp_path / "slow.jsonl")
        close_task = None
        try:
            for index in range(10):
                logger.emit("state", 0, {"index": index})
            async with asyncio.timeout(3):
                while not entered.is_set():
                    await asyncio.sleep(0.001)
            beats = 0
            for index in range(30):
                logger.emit("state", 1, {"index": index + 10})
                await asyncio.sleep(0)
                beats += 1
            assert beats == 30 and not logger.path.exists()
            stream = logger.stream()
            assert (await anext(stream))["data"] == {"index": 0}
            await stream.aclose()
            close_task = asyncio.create_task(logger.close())
            await asyncio.sleep(0)
            assert not close_task.done()
        finally:
            proceed.set()
            if close_task is not None:
                await close_task
            await logger.close()
        assert RunLogger.read(logger.path) == logger.messages
        assert len(logger.messages) == 40

    asyncio.run(exercise())


def test_stream_drains_and_wakes_on_close(tmp_path: Path) -> None:
    """TC-JOURNAL07: subscribers drain queued records, wake on close and terminate."""

    async def exercise() -> None:
        logger = RunLogger(tmp_path / "stream.jsonl")
        stream = logger.stream()
        waiting = asyncio.create_task(anext(stream))
        try:
            await asyncio.sleep(0)
            logger.emit("state", 0, {})
            assert await asyncio.wait_for(waiting, 3) == logger.messages[0]
            waiting = asyncio.create_task(anext(stream))
            await asyncio.sleep(0)
            await logger.close()
            with pytest.raises(StopAsyncIteration):
                await asyncio.wait_for(waiting, 3)
            assert [message async for message in logger.stream()] == logger.messages
            with pytest.raises(RuntimeError, match="closed"):
                logger.emit("event", 1, {})
        finally:
            await logger.close()
            if not waiting.done():
                waiting.cancel()
                await asyncio.gather(waiting, return_exceptions=True)
            await stream.aclose()

    asyncio.run(exercise())


def test_overflow_fails_deterministically_and_preserves_existing_messages(tmp_path: Path) -> None:
    """TC-JOURNAL08: bounded memory rejects overflow without silently dropping replay data."""
    logger = RunLogger(tmp_path / "bounded.jsonl", max_messages=2)
    logger.emit("state", 0, {})
    logger.emit("state", 0.1, {})
    with pytest.raises(RuntimeError, match="message capacity"):
        logger.emit("state", 0.2, {})
    asyncio.run(logger.close())
    assert len(logger.messages) == 2
    assert RunLogger.read(logger.path) == logger.messages
    with pytest.raises(ValueError):
        RunLogger(tmp_path / "invalid.jsonl", max_messages=0)


def test_writer_errors_surface_on_close_without_unhandled_tasks(tmp_path: Path) -> None:
    """TC-JOURNAL09: failed checkpoints preserve previous records and surface at close."""

    class FailingLogger(RunLogger):
        def _save(self, batch: list[Message], append: bool) -> None:
            if append:
                raise OSError("disk unavailable")
            super()._save(batch, append)

    async def exercise() -> None:
        logger = FailingLogger(tmp_path / "error.jsonl")
        try:
            for _ in range(10):
                logger.emit("state", 0, {})
            await checkpointed(logger, 10)
            logger.emit("event", 1, {})
            async with asyncio.timeout(3):
                while logger._write_error is None:
                    await asyncio.sleep(0.001)
            logger.emit("state", 1.1, {})
            assert len(RunLogger.read(logger.path)) == 10
        finally:
            with pytest.raises(OSError, match="disk unavailable"):
                await logger.close()
        assert logger._writer is not None and logger._writer.done()
        assert logger._writer.exception() is None

    asyncio.run(exercise())


def test_cancelled_close_rejoins_single_writer(tmp_path: Path) -> None:
    """TC-JOURNAL10: cancellation never races a second writer or invents run_end."""

    class SlowLogger(RunLogger):
        def _save(self, batch: list[Message], append: bool) -> None:
            entered.set()
            if not proceed.wait(timeout=3):
                raise TimeoutError("test disk gate timed out")
            super()._save(batch, append)

    entered, proceed = threading.Event(), threading.Event()

    async def exercise() -> None:
        logger = SlowLogger(tmp_path / "cancel.jsonl")
        logger.emit("state", 0, {})
        closing = asyncio.create_task(logger.close())
        try:
            async with asyncio.timeout(3):
                while not entered.is_set():
                    await asyncio.sleep(0.001)
            closing.cancel()
            with pytest.raises(asyncio.CancelledError):
                await closing
            assert logger._writer is not None and not logger._writer.done()
        finally:
            proceed.set()
            await logger.close()
            await asyncio.gather(closing, return_exceptions=True)
        assert RunLogger.read(logger.path) == logger.messages
        assert [row["type"] for row in logger.messages] == ["state"]

    asyncio.run(exercise())


def test_read_preserves_legacy_proposal_filter_and_final_valid_json(tmp_path: Path) -> None:
    """TC-JOURNAL11: replay still filters unchecked proposals, including old journals."""
    rows = [
        {"type": "proposal", "t": 0, "data": {"rationale": "unchecked"}},
        {"type": "proposal", "t": 0, "data": {"explanation_source": "validator"}},
        {"type": "validation", "t": 0, "data": {}},
    ]
    path = tmp_path / "legacy.jsonl"
    path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
    assert RunLogger.read(path) == rows[1:]
