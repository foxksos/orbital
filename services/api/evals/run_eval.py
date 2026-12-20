"""Run the assistant eval against the real Claude API, or re-grade saved runs.

    uv run python evals/run_eval.py                 # every case (costs money)
    uv run python evals/run_eval.py --ids plane-pure-10,scope-mars
    uv run python evals/run_eval.py --replay evals/results/<run>.jsonl

A live run sends each question through the same loop the app uses
(``ClaudeRuntime``: same prompt, tools, model and settings) and needs Anthropic
credentials (``ant auth login`` or ``ANTHROPIC_API_KEY``), which a free Models API
call checks before the first question (exit code 2 if they are missing). ``--max-cost`` is a
hard ceiling on estimated spend at list prices, not the actual bill: each
request reserves its worst-case estimate before sending. A run can stop early
and list the cases it skipped. Transcripts and grades go to ``evals/results/``
(not committed); the exit code is 0 when the summary meets the M4 thresholds.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from contextlib import aclosing
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import anthropic
from anthropic import AsyncAnthropic
from grading import Case, EvalSet, Transcript, grade, summarize

from orbital.assistant.runtime import ClaudeRuntime, missing_credentials
from orbital.assistant.sessions import Session, SessionStore
from orbital.assistant.settings import AssistantSettings
from orbital.assistant.tools import load_catalog
from orbital.assistant.view import OrbitsView, OtherView, TransferView, describe

HERE = Path(__file__).resolve().parent
QUESTIONS = HERE / "questions.json"
RESULTS = HERE / "results"


def load_cases(ids: set[str] | None) -> list[Case]:
    cases = EvalSet.model_validate_json(QUESTIONS.read_text(encoding="utf-8")).cases
    if ids:
        unknown = ids - {c.id for c in cases}
        if unknown:
            raise SystemExit(f"unknown case ids: {sorted(unknown)}")
        cases = [c for c in cases if c.id in ids]
    return cases


def view_text(case: Case) -> str | None:
    if case.view is None:
        return None
    model = {"transfer": TransferView, "orbits": OrbitsView}.get(case.view["page"], OtherView)
    return describe(model.model_validate(case.view))


async def run_case(
    runtime: ClaudeRuntime,
    store: SessionStore,
    case: Case,
    case_timeout_s: float | None = None,
    session: Session | None = None,
) -> dict[str, Any]:
    session = session or store.create()
    started = time.perf_counter()
    events: list[tuple[str, dict[str, Any]]] = []
    first_event_s = first_text_s = None
    view = view_text(case)
    timeout_s = store.settings.turn_timeout_s if case_timeout_s is None else case_timeout_s
    try:
        async with asyncio.timeout(timeout_s):
            async with aclosing(runtime.run_turn(session, case.question, view)) as turn:
                async for event in turn:
                    elapsed = time.perf_counter() - started
                    first_event_s = first_event_s if first_event_s is not None else elapsed
                    if event.name == "text" and first_text_s is None:
                        first_text_s = elapsed
                    events.append((event.name, event.data))
    except TimeoutError:
        elapsed = time.perf_counter() - started
        first_event_s = first_event_s if first_event_s is not None else elapsed
        events.append(("error", {"code": "timeout", "message": "Case time limit exceeded."}))
    return {
        "id": case.id,
        "view_text": view,
        "events": events,
        "first_event_s": first_event_s,
        "first_text_s": first_text_s,
        "total_s": time.perf_counter() - started,
        "cost_usd": session.cost_usd,
    }


NO_CREDENTIALS = (
    "no usable Anthropic credentials: ANTHROPIC_API_KEY is not set in this shell (a new "
    "Codespaces secret needs a restart of the codespace) and there is no working "
    "`ant auth login` profile"
)


class PreflightError(Exception):
    """The run cannot start: credentials or model access are missing."""


async def preflight(client: AsyncAnthropic, model: str) -> None:
    """Check credentials and model access with one free Models API call.

    Without it, a run with no credentials fails every question the same way
    in milliseconds; this stops it before the first question with the cause.
    """
    try:
        await client.models.retrieve(model)
    except (TypeError, anthropic.CredentialsError) as error:
        if missing_credentials(error):
            raise PreflightError(NO_CREDENTIALS + f" ({error})") from error
        raise
    except anthropic.AuthenticationError as error:
        raise PreflightError("the API rejected the credentials (HTTP 401)") from error
    except anthropic.PermissionDeniedError as error:
        raise PreflightError("the credentials may not use the API (HTTP 403)") from error
    except anthropic.NotFoundError as error:
        raise PreflightError(f"this account has no access to the model {model}") from error
    except anthropic.APIConnectionError as error:
        raise PreflightError("could not reach the Claude API") from error


class LiveRun(list[dict[str, Any]]):
    """Records from a live run, retaining the runner's additional summary data."""

    skipped: dict[str, str]
    timed_out: list[str]
    estimated_spend_usd: float

    def __init__(
        self,
        records: list[dict[str, Any]],
        skipped: dict[str, str],
        timed_out: list[str],
        estimated_spend_usd: float,
    ) -> None:
        super().__init__(records)
        self.skipped = skipped
        self.timed_out = timed_out
        self.estimated_spend_usd = estimated_spend_usd


async def run_live(
    cases: list[Case],
    concurrency: int,
    max_cost: float,
    client: AsyncAnthropic | None = None,
    case_timeout_s: float | None = None,
) -> LiveRun:

    settings = replace(
        AssistantSettings.from_env(),
        session_budget_usd=max_cost,
        daily_budget_usd=max_cost,
        rate_limit_messages=1_000,
        max_concurrent_turns=concurrency,
    )
    store = SessionStore(settings)
    if client is None:
        try:
            client = AsyncAnthropic(max_retries=3)
        except anthropic.CredentialsError as error:  # a named profile that is missing
            raise PreflightError(NO_CREDENTIALS + f" ({error})") from error
    active_client = client
    async with active_client as api_client:
        await preflight(api_client, settings.model)
        runtime = ClaudeRuntime(api_client, await load_catalog(), store, settings)
        gate = asyncio.Semaphore(concurrency)
        records: list[dict[str, Any]] = []
        skipped: dict[str, str] = {}

        async def one(case: Case) -> None:
            async with gate:
                session = store.create()
                try:
                    refusal = store.admit(session)
                    if refusal is not None:
                        skipped[case.id] = f"{refusal.code}: {refusal.message}"
                        print(f"  skip {case.id}: {skipped[case.id]}", file=sys.stderr)
                        return
                    record = await run_case(runtime, store, case, case_timeout_s, session)
                    budget_error = next(
                        (
                            data
                            for name, data in record["events"]
                            if name == "error" and data.get("code") == "budget_exhausted"
                        ),
                        None,
                    )
                    if budget_error is not None:
                        # Stopped by the budget, not answered badly: listed as
                        # skipped and left out of the grades.
                        skipped[case.id] = f"budget_exhausted: {budget_error['message']}"
                        print(f"  skip {case.id}: {skipped[case.id]}", file=sys.stderr)
                        return
                    records.append(record)
                    if any(
                        name == "error" and data.get("code") == "timeout"
                        for name, data in record["events"]
                    ):
                        print(f"  {case.id}: timed out")
                    else:
                        print(f"  {case.id}: {record['total_s']:.1f} s, ${record['cost_usd']:.4f}")
                finally:
                    store.finish(session)

        await asyncio.gather(*(one(case) for case in cases))
    order = {c.id: n for n, c in enumerate(cases)}
    sorted_records = sorted(records, key=lambda r: order[r["id"]])
    timed_out = [
        record["id"]
        for record in sorted_records
        if any(name == "error" and data.get("code") == "timeout" for name, data in record["events"])
    ]
    return LiveRun(
        sorted_records,
        {case.id: skipped[case.id] for case in cases if case.id in skipped},
        timed_out,
        store.spent_today_usd,
    )


def report(
    cases: list[Case],
    records: list[dict[str, Any]],
    out: Path | None,
    *,
    max_cost_usd: float | None = None,
    skipped: dict[str, str] | None = None,
    timed_out: list[str] | None = None,
    estimated_spend_usd: float | None = None,
) -> int:
    by_id = {c.id: c for c in cases}
    grades = []
    for record in records:
        case = by_id[record["id"]]
        transcript = Transcript.from_events(record["events"])
        result = grade(case, transcript, record.get("view_text"))
        record["grade"] = {**asdict(result), "passed": result.passed}
        grades.append(result)
        if not result.passed:
            print(f"FAIL {case.id}: untraced={result.untraced} {'; '.join(result.notes)}")
            for name in ("tools_ok", "assumptions_ok", "limitation_ok", "scene_ok", "mentions_ok"):
                if getattr(result, name) is False:
                    print(f"     {name} failed")
    summary = summarize(grades)
    firsts = [r["first_event_s"] for r in records if r.get("first_event_s") is not None]
    texts = [r["first_text_s"] for r in records if r.get("first_text_s") is not None]
    summary["latency_s"] = {
        "first_event_median": statistics.median(firsts) if firsts else None,
        "first_text_median": statistics.median(texts) if texts else None,
        "first_text_p90": statistics.quantiles(texts, n=10)[-1] if len(texts) >= 10 else None,
    }
    estimated_spend = (
        sum(r.get("cost_usd", 0.0) for r in records)
        if estimated_spend_usd is None
        else estimated_spend_usd
    )
    skipped = skipped or {}
    timed_out = timed_out or []
    summary["estimated_cost_usd"] = round(estimated_spend, 4)
    summary["skipped"] = skipped
    summary["timed_out"] = timed_out
    summary["budget"] = {
        "max_cost_usd": max_cost_usd,
        "estimated_spend_usd": round(estimated_spend, 4),
    }
    print(json.dumps(summary, indent=2))
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", encoding="utf-8") as handle:
            for record in records:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        out.with_suffix(".summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        print(f"wrote {out}")
    return (
        0
        if summary["meets_thresholds"]
        and not skipped
        and not timed_out
        and (max_cost_usd is None or estimated_spend <= max_cost_usd)
        else 1
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--ids", help="comma-separated case ids (default: all)")
    parser.add_argument("--concurrency", type=int, default=3)
    parser.add_argument(
        "--max-cost",
        type=float,
        default=10.0,
        help="hard ceiling in USD on estimated spend at list prices",
    )
    parser.add_argument(
        "--case-timeout",
        type=float,
        default=AssistantSettings.from_env().turn_timeout_s,
        help="seconds allowed per eval case",
    )
    parser.add_argument("--replay", type=Path, help="re-grade a saved results file")
    args = parser.parse_args()
    ids = set(args.ids.split(",")) if args.ids else None
    cases = load_cases(ids)
    if args.replay:
        records = [
            json.loads(line) for line in args.replay.read_text(encoding="utf-8").splitlines()
        ]
        records = [r for r in records if ids is None or r["id"] in ids]
        return report(cases, records, None)
    print(f"running {len(cases)} cases against the Claude API (estimated cap ${args.max_cost:.2f})")
    try:
        result = asyncio.run(
            run_live(
                cases,
                args.concurrency,
                args.max_cost,
                case_timeout_s=args.case_timeout,
            )
        )
    except PreflightError as error:
        print(f"preflight failed: {error}. No questions were run.", file=sys.stderr)
        return 2
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return report(
        cases,
        result,
        RESULTS / f"{stamp}.jsonl",
        max_cost_usd=args.max_cost,
        skipped=result.skipped,
        timed_out=result.timed_out,
        estimated_spend_usd=result.estimated_spend_usd,
    )


if __name__ == "__main__":
    raise SystemExit(main())
