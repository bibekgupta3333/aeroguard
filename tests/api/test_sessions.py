"""Isolated session/capacity contracts; no server, network or inference required."""

from __future__ import annotations

import asyncio
from http.cookies import SimpleCookie

import pytest
from starlette.requests import Request
from starlette.responses import Response
from starlette.websockets import WebSocket

from backend.api.sessions import AccessError, RunAccessRegistry


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def request(session_id: str | None = None, scheme: str = "http") -> Request:
    headers = (
        [] if session_id is None else [(b"cookie", f"aeroguard_session={session_id}".encode())]
    )
    return Request(
        {
            "type": "http",
            "scheme": scheme,
            "server": ("testserver", 443 if scheme == "https" else 80),
            "path": "/",
            "headers": headers,
        }
    )


def new_session(registry: RunAccessRegistry) -> str:
    return registry.session(request(), Response())


def test_two_owners_and_generic_denials() -> None:
    """TC-SESSION-01: owners read their runs; foreign and unowned runs fail identically."""
    registry = RunAccessRegistry()
    first, second = new_session(registry), new_session(registry)
    registry.reserve(first).claim("first-run")
    registry.reserve(second).claim("second-run")
    registry.require_owner(first, "first-run")
    registry.require_owner(second, "second-run")
    for session_id, run_id in [
        (first, "second-run"),
        (second, "first-run"),
        (first, "persisted-unowned"),
        (None, "first-run"),
        ("forged", "first-run"),
    ]:
        with pytest.raises(AccessError) as caught:
            registry.require_owner(session_id, run_id)
        assert (caught.value.status_code, caught.value.detail) == (404, "Run not found")
        assert first not in str(caught.value) and second not in str(caught.value)
    assert len(registry._sessions) == 2


@pytest.mark.parametrize("scheme,secure", [("http", False), ("https", True)])
def test_cookie_issuance_and_forgery(scheme: str, secure: bool) -> None:
    """TC-SESSION-02: issue protected random cookies; only known cookies resume sessions."""
    registry = RunAccessRegistry()
    response = Response()
    session_id = registry.session(request("forged", scheme), response)
    assert session_id != "forged" and len(session_id) >= 43
    cookie = SimpleCookie()
    cookie.load(response.headers["set-cookie"])
    morsel = cookie["aeroguard_session"]
    assert morsel.value == session_id
    assert morsel["httponly"] and morsel["samesite"] == "strict"
    assert bool(morsel["secure"]) is secure
    assert morsel["path"] == "/" and not morsel["expires"] and not morsel["max-age"]
    resumed = Response()
    assert registry.session(request(session_id, scheme), resumed) == session_id
    assert "set-cookie" not in resumed.headers
    assert RunAccessRegistry.get_session_id(request()) is None
    assert RunAccessRegistry.get_session_id(request("forged")) == "forged"
    websocket = WebSocket(
        {"type": "websocket", "headers": [(b"cookie", f"aeroguard_session={session_id}".encode())]},
        receive=None,
        send=None,
    )
    assert RunAccessRegistry.get_session_id(websocket) == session_id


def test_pending_and_active_share_both_limits() -> None:
    """TC-SESSION-03: reserve before await prevents global and per-session oversubscription."""
    registry = RunAccessRegistry()
    owners = [new_session(registry) for _ in range(5)]
    pending = registry.reserve(owners[0])
    registry.reserve(owners[0]).claim("active")
    with pytest.raises(AccessError) as caught:
        registry.reserve(owners[0])
    assert caught.value.status_code == 429
    for owner in owners[1:4]:
        registry.reserve(owner)
        registry.reserve(owner)
    with pytest.raises(AccessError) as caught:
        registry.reserve(owners[4])
    assert caught.value.status_code == 429
    pending.release()
    pending.release()
    registry.reserve(owners[4]).claim("replacement")
    registry.require_owner(owners[0], "active")


def test_cancellation_and_creation_error_release() -> None:
    """TC-SESSION-04: finally releases a slot after actual async cancellation or failure."""
    registry = RunAccessRegistry(max_global_active=1)
    owner = new_session(registry)

    async def exercise() -> None:
        entered = asyncio.Event()

        async def start() -> None:
            reservation = registry.reserve(owner)
            try:
                entered.set()
                await asyncio.Event().wait()
                reservation.claim("never-created")
            finally:
                reservation.release()

        task = asyncio.create_task(start())
        await entered.wait()
        with pytest.raises(AccessError):
            registry.reserve(owner)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        reservation = registry.reserve(owner)
        with pytest.raises(OSError):
            try:
                raise OSError("creation failed")
            finally:
                reservation.release()
        registry.reserve(owner).claim("after-failure")

    asyncio.run(exercise())


def test_completion_retains_ownership_and_frees_capacity() -> None:
    """TC-SESSION-05: completion frees capacity once but preserves owner-only replay."""
    registry = RunAccessRegistry(max_global_active=1)
    owner, other = new_session(registry), new_session(registry)
    reservation = registry.reserve(owner)
    reservation.claim("finished")
    reservation.release()
    with pytest.raises(AccessError):
        registry.reserve(other)
    registry.finish("finished")
    registry.finish("finished")
    registry.finish("unknown")
    registry.require_owner(owner, "finished")
    with pytest.raises(AccessError):
        registry.require_owner(other, "finished")
    registry.reserve(other).claim("next")
    with pytest.raises(AccessError):
        registry.reserve(owner)


def test_expiration_is_idle_and_mutations_cannot_refresh_unknown() -> None:
    """TC-SESSION-06: expire idle owners at the boundary, pin work, refresh on completion."""
    clock = Clock()
    registry = RunAccessRegistry(clock=clock)
    owner = new_session(registry)
    reservation = registry.reserve(owner)
    clock.now = 3600
    reservation.claim("long-run")
    clock.now = 7200
    registry.require_owner(owner, "long-run")
    registry.finish("long-run")
    clock.now += 3599
    registry.require_owner(owner, "long-run")
    clock.now += 3600
    with pytest.raises(AccessError):
        registry.require_owner(owner, "long-run")
    with pytest.raises(AccessError):
        registry.reserve(owner)
    assert not registry._sessions and not registry._runs
    assert RunAccessRegistry.get_session_id(request(owner)) == owner
    assert not registry._sessions
    assert registry.session(request(owner), Response()) != owner


def test_session_table_is_bounded_and_expired_entries_are_reclaimed() -> None:
    """TC-SESSION-07: cap sessions, reject overload, and reclaim idle sessions without growth."""
    clock = Clock()
    registry = RunAccessRegistry(clock=clock)
    for _ in range(256):
        new_session(registry)
    with pytest.raises(AccessError) as caught:
        new_session(registry)
    assert caught.value.status_code == 503
    assert len(registry._sessions) == 256
    for _ in range(5):
        clock.now += 3600
        new_session(registry)
        assert len(registry._sessions) == 1


def test_retention_is_bounded_and_never_evicts_pending_or_active() -> None:
    """TC-SESSION-08: bound all ownership slots and evict only oldest completed records."""
    registry = RunAccessRegistry()
    owner = new_session(registry)
    registry.reserve(owner).claim("pinned")
    for index in range(1000):
        reservation = registry.reserve(owner)
        assert len(registry._runs) + len(registry._pending) <= 256
        reservation.claim(f"run-{index}")
        registry.finish(f"run-{index}")
    assert len(registry._runs) == 256
    registry.require_owner(owner, "pinned")
    registry.require_owner(owner, "run-999")
    with pytest.raises(AccessError):
        registry.require_owner(owner, "run-0")
    tiny = RunAccessRegistry(max_records=1)
    tiny_owner = new_session(tiny)
    pending = tiny.reserve(tiny_owner)
    with pytest.raises(AccessError):
        tiny.reserve(tiny_owner)
    pending.claim("active")
    with pytest.raises(AccessError):
        tiny.reserve(tiny_owner)
    tiny.finish("active")
    tiny.reserve(tiny_owner).claim("replacement")


def test_reservation_cannot_be_reused_or_steal_an_existing_run() -> None:
    """TC-SESSION-09: released/claimed reservations and duplicate run IDs cannot steal slots."""
    registry = RunAccessRegistry()
    first, second = new_session(registry), new_session(registry)
    claimed = registry.reserve(first)
    claimed.claim("existing")
    with pytest.raises(RuntimeError):
        claimed.claim("another")
    duplicate = registry.reserve(second)
    with pytest.raises(AccessError) as caught:
        duplicate.claim("existing")
    assert caught.value.status_code == 409
    duplicate.release()
    with pytest.raises(RuntimeError):
        duplicate.claim("late")
    registry.require_owner(first, "existing")
    assert registry._sessions[second].occupied == 0
    with pytest.raises(AccessError):
        RunAccessRegistry().require_owner(first, "existing")


@pytest.mark.parametrize(
    "option,value",
    [
        ("max_global_active", 0),
        ("max_session_active", 0),
        ("max_sessions", 0),
        ("max_records", 0),
        ("idle_expiry_s", 0),
        ("idle_expiry_s", float("nan")),
    ],
)
def test_invalid_limits(option: str, value: float) -> None:
    """TC-SESSION-10: reject configurations that disable capacity or idle expiry."""
    with pytest.raises(ValueError):
        RunAccessRegistry(**{option: value})
