"""Session store guardrails, with a controllable clock."""

from __future__ import annotations

from dataclasses import replace

from orbital.assistant.sessions import STALE_TURN_S, SessionStore
from orbital.assistant.settings import AssistantSettings, credentials_configured


class Clock:
    def __init__(self) -> None:
        self.now = 1_000.0
        self.day = "2026-12-18"

    def __call__(self) -> float:
        return self.now


def store(**settings: object) -> tuple[SessionStore, Clock]:
    clock = Clock()
    return (
        SessionStore(replace(AssistantSettings(), **settings), clock, lambda: clock.day),  # type: ignore[arg-type]
        clock,
    )


def test_idle_sessions_expire() -> None:
    s, clock = store(session_ttl_s=60)
    session = s.create()
    clock.now += 61
    assert s.get(session.id) is None


def test_oldest_session_is_dropped_past_the_cap() -> None:
    s, _ = store(max_sessions=2)
    first, second, third = s.create(), s.create(), s.create()
    assert s.get(first.id) is None
    assert s.get(second.id) is second
    assert s.get(third.id) is third


def test_admission_marks_busy_until_finish() -> None:
    s, _ = store()
    session = s.create()
    assert s.admit(session) is None
    refusal = s.admit(session)
    assert refusal is not None
    assert refusal.code == "session_busy"
    s.finish(session)
    assert s.admit(session) is None


def test_abandoned_turn_goes_stale() -> None:
    s, clock = store(max_concurrent_turns=1)
    first, second = s.create(), s.create()
    assert s.admit(first) is None
    refusal = s.admit(second)
    assert refusal is not None
    assert refusal.code == "busy"
    clock.now += STALE_TURN_S + 1
    assert s.admit(second) is None  # the abandoned turn no longer holds a slot
    s.finish(second)
    assert s.admit(first) is None  # nor blocks its own session


def test_rate_window_slides() -> None:
    s, clock = store(rate_limit_messages=2, rate_window_s=60)
    session = s.create()
    for _ in range(2):
        assert s.admit(session) is None
        s.finish(session)
    refusal = s.admit(session)
    assert refusal is not None
    assert refusal.code == "rate_limited"
    assert refusal.retry_after_s is not None
    clock.now += 61
    assert s.admit(session) is None


def test_turn_and_context_limits() -> None:
    s, _ = store(max_turns_per_session=1, max_context_tokens=10)
    session = s.create()
    assert s.admit(session) is None
    s.finish(session)
    refusal = s.admit(session)
    assert refusal is not None
    assert refusal.code == "session_limit"
    other = s.create()
    other.context_tokens = 11
    refusal = s.admit(other)
    assert refusal is not None
    assert refusal.code == "context_full"


def test_budgets_and_the_daily_reset() -> None:
    s, clock = store(session_budget_usd=1.0, daily_budget_usd=2.0)
    session = s.create()
    s.charge(session, 1.0)
    refusal = s.admit(session)
    assert refusal is not None
    assert refusal.code == "session_budget"
    s.charge(s.create(), 1.0)
    refusal = s.admit(s.create())
    assert refusal is not None
    assert refusal.code == "daily_budget"
    clock.day = "2026-12-19"
    assert s.spent_today_usd == 0
    assert s.admit(s.create()) is None


def test_reservations_settle_and_release_without_negative_totals() -> None:
    s, _ = store(session_budget_usd=2.0, daily_budget_usd=3.0)
    session = s.create()
    assert s.reserve(session, 1.0)
    assert s.reserved_today_usd == 1.0
    s.settle(session, 1.0, 0.4)
    assert session.cost_usd == 0.4
    assert s.spent_today_usd == 0.4
    assert s.reserved_today_usd == 0

    assert s.reserve(session, 0.5)
    s.release(session, 0.5)
    s.release(session, 0.5)
    assert s.reserved_today_usd == 0


def test_reservations_bound_the_daily_budget_not_the_conversation() -> None:
    s, _ = store(session_budget_usd=1.0, daily_budget_usd=1.5)
    session = s.create()
    assert s.reserve(session, 0.8)
    # Past the conversation's budget but inside the day's: a turn may finish.
    assert s.reserve(session, 0.3)

    other = s.create()
    assert not s.reserve(other, 0.8)  # 1.9 would pass the daily budget


def test_conversation_budget_is_checked_per_message() -> None:
    s, _ = store(session_budget_usd=1.0, daily_budget_usd=10.0)
    session = s.create()
    assert s.reserve(session, 0.9)
    s.settle(session, 0.9, 1.0)
    refusal = s.admit(session)
    assert refusal is not None
    assert refusal.code == "session_budget"


def test_concurrent_reservations_accumulate_and_rollover_preserves_them() -> None:
    s, clock = store(session_budget_usd=2.0, daily_budget_usd=2.0)
    first, second = s.create(), s.create()
    assert s.reserve(first, 0.75)
    assert s.reserve(second, 0.75)
    assert s.reserved_today_usd == 1.5
    assert not s.reserve(s.create(), 0.6)

    clock.day = "2026-12-19"
    assert s.spent_today_usd == 0
    assert s.reserved_today_usd == 1.5
    s.release(first, 0.75)
    s.release(second, 0.75)
    assert s.reserved_today_usd == 0


def test_settings_from_environment() -> None:
    settings = AssistantSettings.from_env(
        {
            "ORBITAL_ASSISTANT_DAILY_BUDGET_USD": "2.5",
            "ORBITAL_ASSISTANT_MAX_ROUNDS": "4",
            "ORBITAL_ASSISTANT_EFFORT": "high",
            "UNRELATED": "x",
        }
    )
    assert settings.daily_budget_usd == 2.5
    assert settings.max_rounds == 4
    assert settings.effort == "high"
    assert settings.model == "claude-opus-5-5"


def test_credentials_detection() -> None:
    assert not credentials_configured({})
    assert credentials_configured({"ANTHROPIC_API_KEY": "k"})
    assert not credentials_configured({"ANTHROPIC_API_KEY": "k", "ORBITAL_ASSISTANT_ENABLED": "0"})
    assert credentials_configured({"ORBITAL_ASSISTANT_ENABLED": "1"})
