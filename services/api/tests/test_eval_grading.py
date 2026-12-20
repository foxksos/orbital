"""The eval set and its graders, checked offline (no Claude calls)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import anthropic
import pytest
from fake_claude import FakeClaude, Reply, text, tool_use
from grading import Case, EvalSet, Transcript, grade, quoted_numbers, summarize, traces
from run_eval import QUESTIONS, PreflightError, preflight, report, run_case, run_live, view_text

from orbital.assistant.runtime import ClaudeRuntime
from orbital.assistant.sessions import Session, SessionStore
from orbital.assistant.settings import AssistantSettings
from orbital.assistant.tools import load_catalog

EVAL_SET = EvalSet.model_validate_json(Path(QUESTIONS).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- the set


def test_eval_set_size_and_ids() -> None:
    ids = [c.id for c in EVAL_SET.cases]
    assert 30 <= len(ids) <= 50
    assert len(ids) == len(set(ids))


def test_eval_set_names_only_real_tools_and_valid_views() -> None:
    catalog = asyncio.run(load_catalog())
    names = {t.name for t in catalog.tools}
    for case in EVAL_SET.cases:
        for group in case.tools.any_of:
            assert set(group) <= names, case.id
        assert set(case.tools.none_of) <= names, case.id
        if case.view is not None:
            assert view_text(case), case.id


def test_eval_set_covers_every_category() -> None:
    categories = {c.category for c in EVAL_SET.cases}
    assert categories == {
        "hohmann",
        "plane_change",
        "bi_elliptic",
        "orbit",
        "units",
        "scene",
        "validity",
        "out_of_scope",
        "view",
    }


# ---------------------------------------------------------------- number tracing


def test_number_extraction() -> None:
    answer = (
        "Total **3,892.6 m/s** (J2 ignored, J2000 axes, r_b = 100,000 km), i = 28.5°, e = 0.73."
    )
    assert quoted_numbers(answer) == ["3,892.6", "100,000", "28.5", "0.73"]


@pytest.mark.parametrize(
    ("quote", "source"),
    [
        ("3,892.6", 3892.6),
        ("3.9", 3892.6),  # "about 3.9 km/s"
        ("3,900", 3892.6),  # rounded to tens
        ("5.3", 18_990),  # hours
        ("316.5", 18_990),  # minutes
        ("8.178", -8.178),  # sign dropped ("8.178 MJ/kg below zero")
        ("2", 999.0),  # small integers are always fine
    ],
)
def test_traced_quotes(quote: str, source: float) -> None:
    assert traces(quote, [source])


@pytest.mark.parametrize(
    ("quote", "source"),
    [
        ("1,150.2", 4256.0),  # a difference the model computed itself
        ("21", 4256.0),  # a percentage
        ("3,893.6", 3892.6),  # a wrong digit
        ("3,800", 3892.6),  # rounded the wrong way
    ],
)
def test_untraced_quotes(quote: str, source: float) -> None:
    assert not traces(quote, [source])


def _case(**overrides: object) -> Case:
    values: dict[str, object] = {"id": "c", "category": "hohmann", "question": "300 km to GEO?"}
    values.update(overrides)
    return Case.model_validate(values)


def _transcript(answer: str, result: dict[str, object] | None = None) -> Transcript:
    events: list[tuple[str, dict[str, object]]] = []
    if result is not None:
        events.append(("tool_call", {"id": "t", "name": "hohmann_transfer", "arguments": {}}))
        events.append(
            ("tool_result", {"id": "t", "name": "hohmann_transfer", "ok": True, "result": result})
        )
    events.append(("text", {"delta": answer}))
    events.append(("done", {"stop_reason": "end_turn"}))
    return Transcript.from_events(events)


def test_grade_passes_a_good_answer() -> None:
    case = _case(tools={"any_of": [["hohmann_transfer"]]}, assumptions=True)
    result = {"delta_v_total_ms": 3892.6, "time_of_flight": "5 h 16 min 30 s"}
    answer = (
        "It takes **3,892.6 m/s** (about 3.9 km/s) and 5 h 16 min 30 s from 300 km, "
        "assuming two-body motion and impulsive burns."
    )
    graded = grade(case, _transcript(answer, result))
    assert graded.passed, graded


def test_grade_flags_invented_numbers_wrong_tools_and_missing_assumptions() -> None:
    case = _case(tools={"any_of": [["compare_transfers"]]}, assumptions=True)
    graded = grade(case, _transcript("It takes 3,892.6 m/s, about 21% more.", {"x": 3892.6}))
    assert graded.untraced == ["21"]
    assert graded.tools_ok is False
    assert graded.assumptions_ok is False
    assert not graded.passed


def test_grade_checks_limitations_scenes_and_mentions() -> None:
    case = _case(limitation=True, scene=True, must_mention=["sphere of influence"])
    graded = grade(case, _transcript("ORBITAL does not model interplanetary trajectories."))
    assert graded.limitation_ok is True
    assert graded.scene_ok is False
    assert graded.mentions_ok is False


def test_failed_turns_fail() -> None:
    transcript = Transcript.from_events([("error", {"code": "refusal", "message": "no"})])
    graded = grade(_case(), transcript)
    assert not graded.completed
    assert not graded.passed


def test_summary_thresholds() -> None:
    good = grade(_case(), _transcript("Two burns."))
    bad = grade(_case(), _transcript("About 1,234.5 m/s."))
    summary = summarize([good, bad])
    assert summary["rates"]["numbers_trace"] == 0.5
    assert summary["meets_thresholds"] is False
    assert "numbers_trace" in summary["below_threshold"]


# ---------------------------------------------------------------- the runner, offline


def test_runner_end_to_end_with_a_scripted_claude(capsys: pytest.CaptureFixture[str]) -> None:
    case = next(c for c in EVAL_SET.cases if c.id == "hohmann-leo-geo")
    fake = FakeClaude(
        Reply(
            [
                tool_use(
                    "t1",
                    "hohmann_transfer",
                    {"initial_altitude_km": 300, "target_altitude_km": 35_786},
                )
            ],
            "tool_use",
        ),
        Reply(
            [
                text(
                    "A Hohmann transfer needs 3,892.6 m/s and takes 5 h 16 min 30 s "
                    "(two-body, impulsive burns)."
                )
            ]
        ),
    )

    async def go() -> dict[str, object]:
        settings = AssistantSettings()
        store = SessionStore(settings)
        runtime = ClaudeRuntime(fake.client(), await load_catalog(), store, settings)
        return await run_case(runtime, store, case)

    record = asyncio.run(go())
    assert report([case], [record], None) == 0
    assert '"numbers_trace": 1.0' in capsys.readouterr().out


def test_live_runner_respects_small_budget_and_reports_skips(
    capsys: pytest.CaptureFixture[str],
) -> None:
    cases = [_case(id="one"), _case(id="two")]
    fake = FakeClaude()
    result = asyncio.run(run_live(cases, concurrency=1, max_cost=0.00001, client=fake.client()))
    assert result.estimated_spend_usd <= 0.00001
    assert result.skipped.keys() == {"one", "two"}
    assert list(result) == []  # skipped by the budget, so not graded
    assert fake.model_lookups == ["claude-opus-5-5"]  # the free preflight call
    assert fake.requests == []
    assert (
        report(
            cases,
            result,
            None,
            max_cost_usd=0.00001,
            skipped=result.skipped,
            timed_out=result.timed_out,
            estimated_spend_usd=result.estimated_spend_usd,
        )
        == 1
    )
    summary = capsys.readouterr().out
    assert '"max_cost_usd": 1e-05' in summary
    assert '"one"' in summary
    assert '"two"' in summary


def test_live_runner_never_exceeds_max_cost_once_requests_run() -> None:
    """Requests that do run keep the estimated spend under the cap; the cases
    the budget stops are skipped, never graded."""
    usage = {
        "input_tokens": 400,
        "output_tokens": 0,
        "cache_creation_input_tokens": 600,
        "cache_read_input_tokens": 9_000,
    }

    class Endless(FakeClaude):
        async def _handle(self, request: Any) -> Any:
            if not self._replies:
                self._replies.append(
                    Reply([text("Two burns.")], output_tokens=1_500, usage=dict(usage))
                )
            return await super()._handle(request)

    cases = [_case(id=f"case-{n}") for n in range(12)]
    fake = Endless()
    result = asyncio.run(run_live(cases, concurrency=1, max_cost=1.2, client=fake.client()))
    assert result.estimated_spend_usd <= 1.2
    assert len(result) >= 1
    assert result.skipped
    assert len(result) + len(result.skipped) == len(cases)
    assert all(record["events"][-1][0] == "done" for record in result)


def test_preflight_names_missing_credentials(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    client = anthropic.AsyncAnthropic(base_url="http://127.0.0.1:9", max_retries=0)
    with pytest.raises(PreflightError, match="ANTHROPIC_API_KEY"):
        asyncio.run(preflight(client, "claude-opus-5-5"))


def test_a_missing_sign_in_profile_stops_the_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("ANTHROPIC_PROFILE", "no-such-profile")
    with pytest.raises(PreflightError, match="no usable Anthropic credentials"):
        asyncio.run(run_live([_case(id="one")], 1, 5.0))


@pytest.mark.parametrize(
    ("error", "message"),
    [
        ((401, "authentication_error"), "rejected the credentials"),
        ((404, "not_found_error"), "no access to the model claude-opus-5-5"),
    ],
)
def test_preflight_stops_the_run_before_any_question(error: tuple[int, str], message: str) -> None:
    fake = FakeClaude(model_lookup_error=error)
    with pytest.raises(PreflightError, match=message):
        asyncio.run(run_live([_case(id="one")], 1, 5.0, client=fake.client()))
    assert fake.model_lookups == ["claude-opus-5-5"]
    assert fake.requests == []


def test_live_runner_times_out_case_and_finishes_its_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    finished: list[Session] = []
    original_finish = SessionStore.finish

    def finish(store: SessionStore, session: Session) -> None:
        original_finish(store, session)
        finished.append(session)
        assert session.busy_since_s is None

    monkeypatch.setattr(SessionStore, "finish", finish)
    case = _case(id="slow")
    result = asyncio.run(
        run_live(
            [case],
            concurrency=1,
            max_cost=10.0,
            case_timeout_s=0.01,
            client=FakeClaude(Reply(delay_s=0.2)).client(),
        )
    )
    assert result.timed_out == ["slow"]
    assert finished
    record = result[0]
    assert ("error", {"code": "timeout", "message": "Case time limit exceeded."}) in record[
        "events"
    ]
