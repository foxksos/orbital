"""The agent loop against a scripted Claude: requests, tools, failures, history."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from typing import Any

import anthropic
import pytest
from fake_claude import FakeClaude, Reply, fallback, text, thinking, tool_use

from orbital.assistant.bridge import compact_json
from orbital.assistant.prompts import SYSTEM_PROMPT
from orbital.assistant.runtime import ClaudeRuntime, Event, estimate_cost, strict_input
from orbital.assistant.sessions import Session, SessionStore
from orbital.assistant.settings import AssistantSettings, worst_case_request_usd
from orbital.assistant.tools import load_catalog

HOHMANN = {"initial_altitude_km": 300, "target_altitude_km": 35_786}


def run_turns(
    fake: FakeClaude,
    *messages: tuple[str, str | None],
    settings: AssistantSettings | None = None,
) -> tuple[list[list[Event]], Session, SessionStore]:
    """Run each (text, view) as one turn of the same session."""
    settings = settings or AssistantSettings()

    async def go() -> tuple[list[list[Event]], Session, SessionStore]:
        store = SessionStore(settings)
        runtime = ClaudeRuntime(fake.client(), await load_catalog(), store, settings)
        session = store.create()
        turns = []
        for message, view in messages:
            turns.append([event async for event in runtime.run_turn(session, message, view)])
        return turns, session, store

    return asyncio.run(go())


def names(events: list[Event]) -> list[str]:
    collapsed: list[str] = []
    for event in events:
        if not (collapsed and collapsed[-1] == event.name == "text"):
            collapsed.append(event.name)
    return collapsed


def answer(events: list[Event]) -> str:
    return "".join(e.data["delta"] for e in events if e.name == "text")


# ---------------------------------------------------------------- requests


def test_request_shape() -> None:
    fake = FakeClaude(Reply([text("Hello.")]))
    (events,), _, _ = run_turns(fake, ("Hi", None))
    assert names(events) == ["text", "done"]
    request = fake.requests[0]
    assert request["model"] == "claude-opus-5-5"
    assert request["thinking"] == {"type": "adaptive"}
    assert request["output_config"] == {"effort": "medium"}
    assert request["cache_control"] == {"type": "ephemeral"}
    assert request["fallbacks"] == "default"
    assert request["system"] == [{"type": "text", "text": SYSTEM_PROMPT}]
    assert "tool_choice" not in request  # auto; forced choice is a 400 on this model
    assert "temperature" not in request
    tool_names = [t["name"] for t in request["tools"]]
    assert tool_names == sorted(tool_names)
    assert all(t["eager_input_streaming"] is True for t in request["tools"])
    assert request["messages"] == [{"role": "user", "content": [{"type": "text", "text": "Hi"}]}]
    assert "server-side-fallback-2026-07-01" in fake.headers[0]["anthropic-beta"]


def test_prefix_is_append_only_across_rounds_and_turns() -> None:
    """Every request repeats the previous one as its prefix: the cache hits and
    earlier thinking blocks stay valid."""
    fake = FakeClaude(
        Reply([thinking(), tool_use("t1", "hohmann_transfer", HOHMANN)], "tool_use"),
        Reply([text("About 3.9 km/s.")]),
        Reply([text("You're welcome.")]),
    )
    run_turns(fake, ("LEO to GEO?", None), ("Thanks", None))
    first, second, third = fake.requests
    for earlier, later in ((first, second), (second, third)):
        assert later["tools"] == earlier["tools"]
        assert later["system"] == earlier["system"]
        n = len(earlier["messages"])
        assert json.dumps(later["messages"][:n]) == json.dumps(earlier["messages"])


# ---------------------------------------------------------------- tools


def test_tool_round_trip() -> None:
    fake = FakeClaude(
        Reply([thinking(), tool_use("t1", "hohmann_transfer", HOHMANN)], "tool_use"),
        Reply([text("Total Δv is 3,892.6 m/s.")]),
    )
    (events,), session, _ = run_turns(fake, ("LEO to GEO?", None))
    assert names(events) == ["tool_call", "tool_result", "text", "done"]
    call, result = events[0].data, events[1].data
    assert call == {"id": "t1", "name": "hohmann_transfer", "arguments": HOHMANN}
    assert result["ok"] is True
    assert result["server"] == "orbital-mcp"
    assert result["result"]["delta_v_total_ms"] == 3892.6
    assert events[-1].data["rounds"] == 2

    tool_turn = fake.requests[1]["messages"][-1]
    assert tool_turn["role"] == "user"
    (block,) = tool_turn["content"]
    assert block["tool_use_id"] == "t1"
    assert json.loads(block["content"])["delta_v_total_ms"] == 3892.6
    assert "is_error" not in block
    assert [m["role"] for m in session.messages] == ["user", "assistant", "user", "assistant"]


def test_parallel_tool_calls_answer_in_one_user_turn() -> None:
    fake = FakeClaude(
        Reply(
            [
                tool_use("a", "hohmann_transfer", HOHMANN),
                tool_use(
                    "b",
                    "orbit_properties",
                    {"periapsis_altitude_km": 400, "apoapsis_altitude_km": 400},
                ),
            ],
            "tool_use",
        ),
        Reply([text("Done.")]),
    )
    run_turns(fake, ("Two things", None))
    results = fake.requests[1]["messages"][-1]["content"]
    assert [r["tool_use_id"] for r in results] == ["a", "b"]


def test_tool_errors_are_returned_as_errors() -> None:
    fake = FakeClaude(
        Reply(
            [
                tool_use(
                    "t1", "hohmann_transfer", {"initial_altitude_km": 50, "target_altitude_km": 800}
                )
            ],
            "tool_use",
        ),
        Reply([text("That orbit is too low.")]),
    )
    (events,), _, _ = run_turns(fake, ("50 km?", None))
    trace = next(e.data for e in events if e.name == "tool_result")
    assert trace["ok"] is False
    assert trace["error"].startswith("below_minimum_altitude")
    block = fake.requests[1]["messages"][-1]["content"][0]
    assert block["is_error"] is True


def test_scene_tools_emit_a_scene_event() -> None:
    fake = FakeClaude(
        Reply(
            [
                tool_use(
                    "s1",
                    "show_transfer",
                    {"initial_altitude_km": 300, "target_altitude_km": 800, "strategy": "hohmann"},
                )
            ],
            "tool_use",
        ),
        Reply([text("Open it from the button below.")]),
    )
    (events,), _, _ = run_turns(fake, ("Show me", None))
    scene = next(e.data for e in events if e.name == "scene")
    assert scene["id"] == "s1"
    assert scene["directive"]["kind"] == "transfer"


def test_malformed_streamed_input_is_never_run() -> None:
    """Eager input streaming: the API does not validate tool inputs."""
    fake = FakeClaude(
        Reply(
            [
                tool_use(
                    "t1",
                    "hohmann_transfer",
                    HOHMANN,
                    raw='{"initial_altitude_km": 300, "target_altitude_km": 35786,}',
                )
            ],
            "tool_use",
        ),
        Reply([text("Retrying.")]),
    )
    (events,), _, _ = run_turns(fake, ("Go", None))
    if names(events)[0] == "error":  # the SDK itself refused to parse it
        assert events[0].data["code"] == "malformed_tool_input"
        return
    trace = next(e.data for e in events if e.name == "tool_result")
    assert trace["ok"] is False
    assert trace["error"].startswith("invalid_json")


def test_silently_truncated_input_is_never_run() -> None:
    """The SDK's tolerant parser reads '...: 357' (cut from 35786) as a complete
    number; only the strict re-parse catches it."""
    fake = FakeClaude(
        Reply(
            [
                tool_use(
                    "t1",
                    "hohmann_transfer",
                    HOHMANN,
                    raw='{"initial_altitude_km": 300, "target_altitude_km": 357',
                )
            ],
            "tool_use",
        ),
        Reply([text("Retrying.")]),
    )
    (events,), _, _ = run_turns(fake, ("Go", None))
    call = next(e.data for e in events if e.name == "tool_call")
    assert call["arguments"]["target_altitude_km"] == 357  # what the SDK parsed
    trace = next(e.data for e in events if e.name == "tool_result")
    assert trace["ok"] is False
    assert trace["error"].startswith("invalid_json")
    assert fake.requests[1]["messages"][-1]["content"][0]["is_error"] is True


@pytest.mark.parametrize(
    ("raw", "parsed", "expected"),
    [
        ('{"a": 1}', {"a": 1}, {"a": 1}),
        ('{"a": 30', {"a": 30}, "invalid"),
        ("", {}, {}),
        (None, {}, {}),
        ("", {"a": 1}, "invalid"),
    ],
)
def test_strict_input(raw: str | None, parsed: Any, expected: Any) -> None:
    result = strict_input(raw, parsed)
    if expected == "invalid":
        assert type(result).__name__ == "_InvalidInput"
    else:
        assert result == expected


# ---------------------------------------------------------------- failures


def test_refusal_drops_the_turn() -> None:
    fake = FakeClaude(Reply([text("Sure")]), Reply([text("Par")], "refusal"))
    (first, second), session, _ = run_turns(fake, ("Hi", None), ("Something", None))
    assert names(first) == ["text", "done"]
    assert names(second) == ["text", "error"]
    assert second[-1].data["code"] == "refusal"
    assert [m["role"] for m in session.messages] == ["user", "assistant"]


def test_truncated_tool_call_is_not_run() -> None:
    fake = FakeClaude(
        Reply(
            [
                tool_use(
                    "t1",
                    "hohmann_transfer",
                    {"initial_altitude_km": 30},
                    raw='{"initial_altitude_km": 30',
                )
            ],
            "max_tokens",
        ),
    )
    (events,), session, _ = run_turns(fake, ("Go", None))
    assert names(events) == ["error"]
    assert events[0].data["code"] == "cut_off"
    assert session.messages == []


def test_truncated_text_answer_is_kept_and_flagged() -> None:
    fake = FakeClaude(Reply([text("A long answer that stops")], "max_tokens"))
    (events,), session, _ = run_turns(fake, ("Explain", None))
    assert events[-1].name == "done"
    assert events[-1].data["truncated"] is True
    assert len(session.messages) == 2


@pytest.mark.parametrize(
    ("status", "kind", "code"),
    [
        (529, "overloaded_error", "unavailable"),
        (401, "authentication_error", "not_configured"),
        (429, "rate_limit_error", "upstream_rate_limited"),
        (400, "invalid_request_error", "bad_request"),
    ],
)
def test_api_errors_become_error_events(status: int, kind: str, code: str) -> None:
    fake = FakeClaude(Reply(error=(status, kind)))
    (events,), session, store = run_turns(fake, ("Hi", None))
    assert names(events) == ["error"]
    assert events[0].data["code"] == code
    assert session.messages == []
    assert store.reserved_today_usd == 0


def test_daily_budget_below_one_request_sends_nothing_and_rolls_back() -> None:
    fake = FakeClaude(Reply([text("unreachable")]))
    settings = replace(AssistantSettings(), daily_budget_usd=0.00001)
    (events,), session, store = run_turns(fake, ("Hi", None), settings=settings)
    assert names(events) == ["error"]
    assert events[0].data["code"] == "budget_exhausted"
    assert fake.requests == []
    assert session.messages == []
    assert store.reserved_today_usd == 0


def test_one_request_budget_allows_tool_round_then_refuses_and_rolls_back() -> None:
    async def go() -> tuple[list[Event], Session, SessionStore, FakeClaude]:
        catalog = await load_catalog()
        base = replace(AssistantSettings(), max_tokens=1)
        messages = [{"role": "user", "content": [{"type": "text", "text": "Go"}]}]
        temporary = ClaudeRuntime(FakeClaude().client(), catalog, SessionStore(base), base)
        params = temporary.request_params(messages)
        prompt_chars = len(
            compact_json(
                {
                    "system": params["system"],
                    "tools": params["tools"],
                    "messages": params["messages"],
                }
            )
        )
        budget = worst_case_request_usd(base, prompt_chars)
        settings = replace(base, session_budget_usd=budget, daily_budget_usd=budget)
        store = SessionStore(settings)
        session = store.create()
        fake = FakeClaude(
            Reply(
                [tool_use("t", "get_model_card", {})],
                "tool_use",
                usage={
                    "input_tokens": prompt_chars // 2,
                    "output_tokens": 0,
                    "cache_creation_input_tokens": 0,
                    "cache_read_input_tokens": 0,
                },
                output_tokens=0,
            ),
            Reply([text("unreachable")]),
        )
        runtime = ClaudeRuntime(fake.client(), catalog, store, settings)
        events = [event async for event in runtime.run_turn(session, "Go", None)]
        return events, session, store, fake

    events, session, store, fake = asyncio.run(go())
    assert fake.requests
    assert len(fake.requests) == 1
    assert events[-1].name == "error"
    assert events[-1].data["code"] == "budget_exhausted"
    assert session.messages == []
    assert store.reserved_today_usd == 0


def test_round_cap() -> None:
    loop = Reply([tool_use("t", "get_model_card", {})], "tool_use")
    fake = FakeClaude(loop, repeat_last=True)
    settings = replace(AssistantSettings(), max_rounds=3)
    (events,), session, _ = run_turns(fake, ("Loop", None), settings=settings)
    assert events[-1].name == "error"
    assert events[-1].data["code"] == "too_many_rounds"
    assert len(fake.requests) == 3
    assert session.messages == []


def test_failed_turn_after_tool_rounds_restores_the_last_good_state() -> None:
    fake = FakeClaude(
        Reply([text("First answer.")]),
        Reply([tool_use("t1", "hohmann_transfer", HOHMANN)], "tool_use"),
        Reply(error=(529, "overloaded_error")),
    )
    (_, second), session, _ = run_turns(fake, ("One", "[view A]"), ("Two", "[view B]"))
    assert names(second) == ["tool_call", "tool_result", "error"]
    assert [m["role"] for m in session.messages] == ["user", "system", "assistant"]
    assert session.last_view == "[view A]"


def test_a_conversation_can_ask_several_questions_with_default_budgets() -> None:
    """Regression: worst-case reservations (about $0.90 a request) once counted
    against the $1 conversation budget and refused every second question."""
    usage = {
        "input_tokens": 400,
        "output_tokens": 0,
        "cache_creation_input_tokens": 600,
        "cache_read_input_tokens": 9_000,
    }
    replies = []
    for _ in range(5):
        replies.append(
            Reply(
                [tool_use("t", "hohmann_transfer", HOHMANN)],
                "tool_use",
                output_tokens=1_500,
                usage=dict(usage),
            )
        )
        replies.append(Reply([text("3,892.6 m/s.")], output_tokens=1_500, usage=dict(usage)))
    turns, session, _ = run_turns(FakeClaude(*replies), *[(f"Q{n}", None) for n in range(5)])
    assert [events[-1].name for events in turns] == ["done"] * 5
    assert session.cost_usd < AssistantSettings().session_budget_usd


def no_credentials_client(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> anthropic.AsyncAnthropic:
    """A client with no credential anywhere, aimed at a dead address."""
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    return anthropic.AsyncAnthropic(base_url="http://127.0.0.1:9", max_retries=0)


def test_missing_credentials_are_reported_as_not_configured(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    """The SDK raises a plain TypeError before sending; it must not read as an
    unexplained internal error (it did, in the first live eval run)."""
    client = no_credentials_client(monkeypatch, tmp_path)

    async def go() -> list[Event]:
        settings = AssistantSettings()
        store = SessionStore(settings)
        runtime = ClaudeRuntime(client, await load_catalog(), store, settings)
        return [e async for e in runtime.run_turn(store.create(), "Hi", None)]

    (event,) = asyncio.run(go())
    assert event.name == "error"
    assert event.data["code"] == "not_configured"
    assert "ANTHROPIC_API_KEY" in event.data["message"]


# ---------------------------------------------------------------- fallbacks


def test_mid_output_fallback_echoes_only_valid_blocks() -> None:
    fake = FakeClaude(
        Reply(
            [
                thinking("declined"),
                text("Partial "),
                tool_use("old", "get_model_card", {}),
                fallback(),
                thinking(""),
                tool_use("new", "hohmann_transfer", HOHMANN),
            ],
            "tool_use",
            model="claude-opus-5",
            final_usage={
                "iterations": [
                    {"type": "message", "input_tokens": 100, "output_tokens": 5},
                    {
                        "type": "fallback_message",
                        "model": "claude-opus-5",
                        "input_tokens": 100,
                        "output_tokens": 30,
                    },
                ]
            },
        ),
        Reply([text("Done.")], model="claude-opus-5"),
    )
    (events,), _, _ = run_turns(fake, ("Go", None))
    calls = [e.data["id"] for e in events if e.name == "tool_call"]
    assert calls == ["new"]
    echoed = fake.requests[1]["messages"][1]["content"]
    assert [b["type"] for b in echoed] == ["text", "fallback", "thinking", "tool_use"]
    assert echoed[1]["from"] == {"model": "claude-opus-5-5"}
    assert events[-1].data["fallback"] is True
    assert events[-1].data["model"] == "claude-opus-5"


# ---------------------------------------------------------------- view and accounting


def test_view_message_is_sent_only_when_it_changes() -> None:
    fake = FakeClaude(Reply([text("a")]), Reply([text("b")]), Reply([text("c")]))
    _, session, _ = run_turns(fake, ("1", "[view A]"), ("2", "[view A]"), ("3", "[view B]"))
    roles = [m["role"] for m in session.messages]
    assert roles == [
        "user",
        "system",
        "assistant",
        "user",
        "assistant",
        "user",
        "system",
        "assistant",
    ]
    assert fake.requests[0]["messages"][-1] == {"role": "system", "content": "[view A]"}


def test_usage_is_charged_to_the_session_and_the_day() -> None:
    fake = FakeClaude(Reply([text("a")], output_tokens=100))
    (events,), session, store = run_turns(fake, ("1", None))
    usage = events[-1].data["usage"]
    assert usage["cache_read_input_tokens"] == 4_000
    expected = (120 * 4 + 100 * 20 + 4_000 * 0.2) / 1e6
    assert session.cost_usd == pytest.approx(expected)
    assert store.spent_today_usd == pytest.approx(expected)
    assert session.context_tokens == 4_120


def test_unknown_models_are_priced_conservatively() -> None:
    class U:
        input_tokens, output_tokens = 1_000_000, 0
        cache_creation_input_tokens = cache_read_input_tokens = 0
        iterations = None

    assert estimate_cost(U(), "claude-opus-5-5") == pytest.approx(4.0)
    assert estimate_cost(U(), "some-future-model") == pytest.approx(5.0)
