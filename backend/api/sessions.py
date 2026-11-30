"""Single-worker, event-loop-confined run ownership and admission control.

Reserve synchronously before awaiting runner creation; claim immediately afterward.
Use ``finally: reservation.release()`` even on cancellation (release is a no-op
after claim). The runner's completion/cancellation callback must call ``finish``.
All methods are synchronous so admission checks cannot interleave across awaits.

Ownership is ephemeral: unknown, expired, evicted and restart-era persisted runs
all fail closed. Any legacy persisted-replay exception belongs explicitly in the
parent API; never use that exception for control or WebSocket authorization.
Session IDs are bearer secrets and must not be logged or included in responses
other than the HttpOnly cookie. Construct and inject one registry per app worker.
"""

from __future__ import annotations

import secrets
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from time import monotonic

from starlette.requests import HTTPConnection, Request
from starlette.responses import Response


class AccessError(Exception):
    """Transport-neutral error; the parent maps status_code/detail to HTTP or WS."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


@dataclass(repr=False)
class _Session:
    last_seen: float
    occupied: int = 0


@dataclass(repr=False)
class _Run:
    session_id: str
    active: bool = True


class RunReservation:
    """A pending slot. Release in finally; finish the run separately after claim."""

    def __init__(self, registry: RunAccessRegistry) -> None:
        self._registry = registry

    def claim(self, run_id: str) -> None:
        """Transfer the pending slot to a unique run, without changing capacity."""
        self._registry._claim(self, run_id)

    def release(self) -> None:
        """Release an unclaimed slot, idempotently, including on cancellation."""
        self._registry._release(self)


class RunAccessRegistry:
    """Bound pending/active work, browser sessions and retained run ownership."""

    COOKIE_NAME = "aeroguard_session"

    def __init__(
        self,
        *,
        clock: Callable[[], float] = monotonic,
        max_global_active: int = 8,
        max_session_active: int = 2,
        max_sessions: int = 256,
        idle_expiry_s: float = 3600,
        max_records: int = 256,
    ) -> None:
        if min(max_global_active, max_session_active, max_sessions, max_records) < 1:
            raise ValueError("Capacity limits must be positive")
        if not 0 < idle_expiry_s < float("inf"):
            raise ValueError("Idle expiry must be positive and finite")
        self._clock = clock
        self._max_global_active = max_global_active
        self._max_session_active = max_session_active
        self._max_sessions = max_sessions
        self._idle_expiry_s = idle_expiry_s
        self._max_records = max_records
        self._sessions: dict[str, _Session] = {}
        self._pending: dict[RunReservation, str] = {}
        self._runs: OrderedDict[str, _Run] = OrderedDict()

    @staticmethod
    def get_session_id(connection: HTTPConnection) -> str | None:
        """Read an untrusted cookie for HTTP or WS; do not create/refresh anything.

        Mutation/read/WS handlers pass this value to require_owner. Only session()
        is allowed to replace an unknown cookie with a newly issued session.
        """
        return connection.cookies.get(RunAccessRegistry.COOKIE_NAME)

    def session(self, request: Request, response: Response) -> str:
        """Reuse a known session or issue a cryptographically random browser cookie."""
        now = self._clock()
        self._prune(now)
        session_id = self.get_session_id(request)
        if session_id in self._sessions:
            self._sessions[session_id].last_seen = now
            return session_id
        if len(self._sessions) >= self._max_sessions:
            raise AccessError(503, "Session capacity reached")
        session_id = secrets.token_urlsafe(32)
        while session_id in self._sessions:
            session_id = secrets.token_urlsafe(32)
        self._sessions[session_id] = _Session(now)
        response.set_cookie(
            self.COOKIE_NAME,
            session_id,
            httponly=True,
            samesite="strict",
            secure=request.url.scheme == "https",
            path="/",
        )
        return session_id

    def discard_unused(self, session_id: str | None) -> None:
        """Reclaim a failed admission that created no run or pending work."""
        session = self._sessions.get(session_id) if session_id is not None else None
        if (
            session is not None
            and not session.occupied
            and not any(run.session_id == session_id for run in self._runs.values())
        ):
            del self._sessions[session_id]

    def reserve(self, session_id: str) -> RunReservation:
        """Atomically admit pending work; pending plus active slots share limits."""
        now = self._clock()
        self._prune(now)
        session = self._known_session(session_id)
        if (
            session.occupied >= self._max_session_active
            or sum(item.occupied for item in self._sessions.values()) >= self._max_global_active
        ):
            raise AccessError(429, "Run capacity reached")
        if len(self._runs) + len(self._pending) >= self._max_records:
            oldest = next((key for key, run in self._runs.items() if not run.active), None)
            if oldest is None:
                raise AccessError(429, "Run capacity reached")
            del self._runs[oldest]
        reservation = RunReservation(self)
        self._pending[reservation] = session_id
        session.occupied += 1
        session.last_seen = now
        return reservation

    def require_owner(self, session_id: str | None, run_id: str) -> None:
        """Authorize before reads, mutations or WS acceptance; never reveal owners."""
        now = self._clock()
        self._prune(now)
        session = self._known_session(session_id)
        run = self._runs.get(run_id)
        if run is None or run.session_id != session_id:
            raise AccessError(404, "Run not found")
        session.last_seen = now

    def finish(self, run_id: str) -> None:
        """Free active capacity once; retain ownership until eviction or idle expiry.

        This is a trusted lifecycle callback, not an authorization entry point.
        Completion starts a fresh idle interval so a long run remains replayable.
        """
        now = self._clock()
        run = self._runs.get(run_id)
        if run is not None and run.active:
            run.active = False
            session = self._sessions[run.session_id]
            session.occupied -= 1
            session.last_seen = now
            self._runs.move_to_end(run_id)
        self._prune(now)

    def _known_session(self, session_id: str | None) -> _Session:
        session = self._sessions.get(session_id) if session_id is not None else None
        if session is None:
            raise AccessError(404, "Run not found")
        return session

    def _claim(self, reservation: RunReservation, run_id: str) -> None:
        session_id = self._pending.get(reservation)
        if session_id is None:
            raise RuntimeError("Reservation is no longer pending")
        if not run_id or run_id in self._runs:
            raise AccessError(409, "Run unavailable")
        self._runs[run_id] = _Run(session_id)
        del self._pending[reservation]
        self._sessions[session_id].last_seen = self._clock()

    def _release(self, reservation: RunReservation) -> None:
        session_id = self._pending.pop(reservation, None)
        if session_id is not None:
            session = self._sessions[session_id]
            session.occupied -= 1
            session.last_seen = self._clock()

    def _prune(self, now: float) -> None:
        expired = {
            key
            for key, session in self._sessions.items()
            if not session.occupied and now - session.last_seen >= self._idle_expiry_s
        }
        for key in expired:
            del self._sessions[key]
        if expired:
            self._runs = OrderedDict(
                (key, run) for key, run in self._runs.items() if run.session_id not in expired
            )
