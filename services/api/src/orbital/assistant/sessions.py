"""Conversations held in memory, and the guardrails that admit a new message.

Sessions live in this process only: a restart forgets them, and nothing is
written to disk (an educational app should not keep students' chats it does
not need). Each session keeps the Messages API history append-only, which
keeps the prompt cache warm and earlier thinking blocks valid.

Without authentication (milestone M6) every limit here can be sidestepped by
starting new sessions, so the process-wide limits (daily budget, concurrent
turns) are the ones that bound spending.
"""

from __future__ import annotations

import secrets
import time
from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Final

from orbital.assistant.settings import AssistantSettings

#: A turn that has not released its slot after this long is treated as gone
#: (for example a stream the client abandoned before it started).
STALE_TURN_S: Final = 600.0


@dataclass
class Session:
    id: str
    created_s: float
    last_used_s: float
    messages: list[dict[str, Any]] = field(default_factory=list)
    turns: int = 0
    cost_usd: float = 0.0
    #: Prompt size of the most recent request, in tokens.
    context_tokens: int = 0
    #: The last view description sent to Claude, to send it again only on change.
    last_view: str | None = None
    recent_s: deque[float] = field(default_factory=deque)
    busy_since_s: float | None = None


@dataclass(frozen=True)
class Refusal:
    """Why a message was not admitted, as an HTTP status and a stable code."""

    status: int
    code: str
    message: str
    retry_after_s: int | None = None


def _today() -> str:
    return datetime.now(UTC).date().isoformat()


class SessionStore:
    def __init__(
        self,
        settings: AssistantSettings,
        clock: Callable[[], float] = time.monotonic,
        today: Callable[[], str] = _today,
    ) -> None:
        self.settings = settings
        self._clock = clock
        self._today = today
        self._sessions: OrderedDict[str, Session] = OrderedDict()
        self._active: dict[str, float] = {}
        self._day = today()
        self._spent_today_usd = 0.0
        self._reserved_today_usd = 0.0
        self._reserved_by_session: dict[str, float] = {}

    # ------------------------------------------------------------ sessions

    def create(self) -> Session:
        self._evict()
        now = self._clock()
        session = Session(id=secrets.token_urlsafe(18), created_s=now, last_used_s=now)
        self._sessions[session.id] = session
        while len(self._sessions) > self.settings.max_sessions:
            oldest_id, oldest = next(iter(self._sessions.items()))
            if self._busy(oldest):
                break
            del self._sessions[oldest_id]
        return session

    def get(self, session_id: str) -> Session | None:
        self._evict()
        session = self._sessions.get(session_id)
        if session is not None:
            self._sessions.move_to_end(session_id)
        return session

    def __len__(self) -> int:
        return len(self._sessions)

    def _evict(self) -> None:
        cutoff = self._clock() - self.settings.session_ttl_s
        for session_id, session in list(self._sessions.items()):
            if session.last_used_s < cutoff and not self._busy(session):
                del self._sessions[session_id]

    def _busy(self, session: Session) -> bool:
        since = session.busy_since_s
        return since is not None and self._clock() - since < STALE_TURN_S

    # ------------------------------------------------------------ admission

    def admit(self, session: Session) -> Refusal | None:
        """Check every guardrail; on success, mark the turn as started."""
        s, now = self.settings, self._clock()
        self._roll_day()
        if self._busy(session):
            return Refusal(409, "session_busy", "Claude is still answering the last message.")
        if session.turns >= s.max_turns_per_session:
            return Refusal(429, "session_limit", "This conversation has reached its message limit.")
        if session.context_tokens > s.max_context_tokens:
            return Refusal(429, "context_full", "This conversation is too long; start a new one.")
        if (
            session.cost_usd + self._reserved_by_session.get(session.id, 0.0)
            >= s.session_budget_usd
        ):
            return Refusal(429, "session_budget", "This conversation has used its budget.")
        if self._spent_today_usd + self._reserved_today_usd >= s.daily_budget_usd:
            return Refusal(
                503, "daily_budget", "The assistant's daily budget is used up; try tomorrow."
            )
        while session.recent_s and now - session.recent_s[0] >= s.rate_window_s:
            session.recent_s.popleft()
        if len(session.recent_s) >= s.rate_limit_messages:
            wait = int(s.rate_window_s - (now - session.recent_s[0])) + 1
            return Refusal(429, "rate_limited", "Too many messages; wait a moment.", wait)
        self._active = {k: t for k, t in self._active.items() if now - t < STALE_TURN_S}
        if len(self._active) >= s.max_concurrent_turns:
            return Refusal(503, "busy", "The assistant is busy; try again shortly.", 5)
        session.recent_s.append(now)
        session.turns += 1
        session.busy_since_s = now
        session.last_used_s = now
        self._active[session.id] = now
        return None

    def finish(self, session: Session) -> None:
        session.busy_since_s = None
        session.last_used_s = self._clock()
        self._active.pop(session.id, None)

    # ------------------------------------------------------------ spending

    def reserve(self, session: Session, amount: float) -> bool:
        """Reserve a request's worst-case estimated spend before it is sent.

        The reservation is a hard check against the **daily** budget only, the
        limit that bounds spending (the eval sets it to ``--max-cost``). The
        per-conversation budget is checked once per message in ``admit``:
        worst-case reservations (about $0.90 a request) against it would refuse
        a conversation's second question long before it had spent its budget.
        """
        if amount < 0:
            raise ValueError("reservation amount must not be negative")
        self._roll_day()
        session_reserved = self._reserved_by_session.get(session.id, 0.0)
        if (
            self._spent_today_usd + self._reserved_today_usd + amount
            > self.settings.daily_budget_usd
        ):
            return False
        self._reserved_by_session[session.id] = session_reserved + amount
        self._reserved_today_usd += amount
        return True

    def settle(self, session: Session, reserved: float, actual_cost_usd: float) -> None:
        """Replace an outstanding reservation with the response's estimated cost."""
        self._release_reservation(session, reserved)
        self.charge(session, actual_cost_usd)

    def release(self, session: Session, amount: float) -> None:
        """Release a request reservation when the request does not complete."""
        self._release_reservation(session, amount)

    def _release_reservation(self, session: Session, amount: float) -> None:
        if amount < 0:
            raise ValueError("reservation amount must not be negative")
        session_reserved = self._reserved_by_session.get(session.id, 0.0)
        released = min(session_reserved, amount)
        remaining = max(0.0, session_reserved - released)
        if remaining:
            self._reserved_by_session[session.id] = remaining
        else:
            self._reserved_by_session.pop(session.id, None)
        self._reserved_today_usd = max(0.0, self._reserved_today_usd - released)

    def charge(self, session: Session, cost_usd: float) -> None:
        self._roll_day()
        session.cost_usd += cost_usd
        self._spent_today_usd += cost_usd

    @property
    def spent_today_usd(self) -> float:
        self._roll_day()
        return self._spent_today_usd

    @property
    def reserved_today_usd(self) -> float:
        self._roll_day()
        return self._reserved_today_usd

    def _roll_day(self) -> None:
        today = self._today()
        if today != self._day:
            self._day = today
            self._spent_today_usd = 0.0
