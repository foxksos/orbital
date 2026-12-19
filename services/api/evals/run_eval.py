"""Run the assistant eval against the real Claude API, or re-grade saved runs.

    uv run python evals/run_eval.py                 # every case (costs money)
    uv run python evals/run_eval.py --ids plane-pure-10,scope-mars
    uv run python evals/run_eval.py --replay evals/results/<run>.jsonl

A live run sends each question through the same loop the app uses
(``ClaudeRuntime``: same prompt, tools, model and settings) and needs Anthropic
credentials (``ant auth login`` or ``ANTHROPIC_API_KEY``). It stops starting new
cases once the estimated spend passes ``--max-cost``. Transcripts and grades go
to ``evals/results/`` (not committed); the exit code is 0 when the summary
meets the M4 thresholds.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from grading import Case, EvalSet, Transcript, grade, summarize

from orbital.assistant.runtime import ClaudeRuntime
from orbital.assistant.sessions import SessionStore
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


async def run_case(runtime: ClaudeRuntime, store: SessionStore, case: Case) -> dict[str, Any]:
    session = store.create()
    started = time.perf_counter()
    events: list[tuple[str, dict[str, Any]]] = []
    first_event_s = first_text_s = None
    view = view_text(case)
    async for event in runtime.run_turn(session, case.question, view):
        elapsed = time.perf_counter() - started
        first_event_s = first_event_s if first_event_s is not None else elapsed
        if event.name == "text" and first_text_s is None:
            first_text_s = elapsed
        events.append((event.name, event.data))
    return {
        "id": case.id,
        "view_text": view,
        "events": events,
        "first_event_s": first_event_s,
        "first_text_s": first_text_s,
        "total_s": time.perf_counter() - started,
        "cost_usd": session.cost_usd,
    }


async def run_live(cases: list[Case], concurrency: int, max_cost: float) -> list[dict[str, Any]]:
    from anthropic import AsyncAnthropic

    settings = replace(
        AssistantSettings.from_env(),
        session_budget_usd=max_cost,
        daily_budget_usd=max_cost,
        rate_limit_messages=1_000,
        max_concurrent_turns=concurrency,
    )
    store = SessionStore(settings)
    async with AsyncAnthropic(max_retries=3) as client:
        runtime = ClaudeRuntime(client, await load_catalog(), store, settings)
        gate = asyncio.Semaphore(concurrency)
        records: list[dict[str, Any]] = []

        async def one(case: Case) -> None:
            async with gate:
                if store.spent_today_usd >= max_cost:
                    print(f"  skip {case.id}: budget of ${max_cost:.2f} reached", file=sys.stderr)
                    return
                record = await run_case(runtime, store, case)
                records.append(record)
                print(f"  {case.id}: {record['total_s']:.1f} s, ${record['cost_usd']:.4f}")

        await asyncio.gather(*(one(case) for case in cases))
    order = {c.id: n for n, c in enumerate(cases)}
    return sorted(records, key=lambda r: order[r["id"]])


def report(cases: list[Case], records: list[dict[str, Any]], out: Path | None) -> int:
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
    summary["estimated_cost_usd"] = round(sum(r.get("cost_usd", 0.0) for r in records), 4)
    print(json.dumps(summary, indent=2))
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", encoding="utf-8") as handle:
            for record in records:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        out.with_suffix(".summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        print(f"wrote {out}")
    return 0 if summary["meets_thresholds"] else 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--ids", help="comma-separated case ids (default: all)")
    parser.add_argument("--concurrency", type=int, default=3)
    parser.add_argument("--max-cost", type=float, default=10.0, help="USD, estimated")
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
    records = asyncio.run(run_live(cases, args.concurrency, args.max_cost))
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return report(cases, records, RESULTS / f"{stamp}.jsonl")


if __name__ == "__main__":
    raise SystemExit(main())
