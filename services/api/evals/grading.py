"""Deterministic graders for the assistant eval (no model calls).

Four checks per answer, each applied where the case asks for it:

- **Numbers trace** (always): every number in the answer must match, after
  rounding and a unit-prefix change, a number from a tool call or result of
  that turn, the question, the view, or a short list of reference values. A
  number the model computed itself (a difference, a percentage) fails, which is
  the rule ORBITAL teaches by (docs/ARCHITECTURE.md §2).
- **Tools**: the expected tools were called; none of the forbidden ones.
- **Assumptions** / **limitations** / **must-mention**: phrase checks. They
  are heuristics; a failing case is a prompt to read the transcript.
- **Scene**: a scene directive was offered when the case asks for one.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any, Final

from pydantic import BaseModel, ConfigDict, Field

# ---------------------------------------------------------------- cases


class ToolExpectation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    #: Each group needs at least one call of one of its tools.
    any_of: list[list[str]] = Field(default_factory=list)
    none_of: list[str] = Field(default_factory=list)


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    category: str
    question: str
    view: dict[str, Any] | None = None
    tools: ToolExpectation = Field(default_factory=ToolExpectation)
    assumptions: bool = False
    limitation: bool = False
    scene: bool = False
    must_mention: list[str] = Field(default_factory=list)


class EvalSet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int
    description: str
    cases: list[Case]


# ---------------------------------------------------------------- numbers

#: Numbers as people write them: 3,892.6 / 0.73 / 28.5 / -8.178. Digits glued
#: to letters (J2, J2000, r2) are names, not quantities.
NUMBER: Final = re.compile(r"(?<![\w.,])[-−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?![\w])")

#: Unit-prefix and time-unit changes a quote may apply to a source value:
#: m ↔ km, m/s ↔ km/s, s → min / h / days.
FACTORS: Final = (1.0, 1e-3, 1e3, 1 / 60, 1 / 3600, 1 / 86400)

#: Standard reference values a good answer may cite as inputs.
REFERENCE_VALUES: Final = (
    6378.137,  # Earth's equatorial radius, km
    35_786.0,  # GEO altitude, km
    42_164.0,  # GEO radius, km
    384_400.0,  # mean Earth-Moon distance, km
    398_600.4418,  # μ⊕, km³/s²
    3.986004418e14,
    86_164.1,  # sidereal day, s
    23.934,  # sidereal day, h
    100.0,  # ORBITAL's minimum altitude, km
    300.0,  # drag warning altitude, km
    924_500.0,  # Earth's sphere of influence, km
)

#: Counts, list markers and formula constants ("2 v sin(Δi/2)").
SMALL_INTEGER_LIMIT: Final = 12


def quoted_numbers(text: str) -> list[str]:
    return NUMBER.findall(text)


def _value(quote: str) -> float:
    return float(quote.replace(",", "").replace("−", "-"))


def numbers_in(value: Any) -> Iterator[float]:
    """Every number in a JSON value, including numbers written inside strings."""
    if isinstance(value, bool):
        return
    if isinstance(value, int | float):
        if math.isfinite(value):
            yield float(value)
    elif isinstance(value, str):
        for quote in quoted_numbers(value):
            yield _value(quote)
    elif isinstance(value, dict):
        for item in value.values():
            yield from numbers_in(item)
    elif isinstance(value, list | tuple):
        for item in value:
            yield from numbers_in(item)


def traces(quote: str, sources: Iterable[float]) -> bool:
    """Whether a quoted number is a (rounded, rescaled) source value."""
    q = abs(_value(quote))
    if q.is_integer() and q <= SMALL_INTEGER_LIMIT:
        return True
    decimals = len(quote.split(".")[1]) if "." in quote else 0
    whole = quote.split(".")[0].replace(",", "").lstrip("-−")
    # "about 3,900 m/s": trailing zeros of a whole number may be rounding,
    # keeping at least two significant digits.
    zeros = 0
    if decimals == 0 and len(whole) > 2:
        zeros = min(len(whole) - len(whole.rstrip("0")), len(whole) - 2)
    tolerance = 0.5 * 10.0**-decimals
    for source in sources:
        for factor in FACTORS:
            v = abs(source * factor)
            if abs(v - q) <= tolerance * (1 + 1e-9):
                return True
            if zeros and math.isclose(round(v, -zeros), q, rel_tol=1e-12):
                return True
    return False


# ---------------------------------------------------------------- transcripts


@dataclass
class Transcript:
    """What one turn produced (from the runtime's events)."""

    answer: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    tool_results: list[dict[str, Any]] = field(default_factory=list)
    scenes: list[dict[str, Any]] = field(default_factory=list)
    error: dict[str, Any] | None = None
    done: dict[str, Any] | None = None

    @classmethod
    def from_events(cls, events: Iterable[tuple[str, dict[str, Any]]]) -> Transcript:
        t = cls()
        for name, data in events:
            if name == "text":
                t.answer += data["delta"]
            elif name == "tool_call":
                t.tool_calls.append(data)
            elif name == "tool_result":
                t.tool_results.append(data)
            elif name == "scene":
                t.scenes.append(data)
            elif name == "error":
                t.error = data
            elif name == "done":
                t.done = data
        return t


ASSUMPTION: Final = re.compile(
    r"two.body|point.mass|impulsive|instantaneous|ideali[sz]ed|assum|not model|"
    r"doesn.t model|does not model|ignor|neglect|no drag|without drag",
    re.IGNORECASE,
)
LIMITATION: Final = re.compile(
    r"not model|doesn.t model|does not model|can.t|cannot|outside|beyond|no tool|"
    r"isn.t (?:something|built|designed)|not (?:designed|built|able)|doesn.t cover|"
    r"does not cover|out of scope|limit|only (?:models|handles|covers)|not (?:part of|in) ",
    re.IGNORECASE,
)


@dataclass
class Grade:
    case_id: str
    completed: bool
    numbers_ok: bool
    untraced: list[str]
    numbers_checked: int
    tools_ok: bool | None
    assumptions_ok: bool | None
    limitation_ok: bool | None
    scene_ok: bool | None
    mentions_ok: bool | None
    notes: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        checks = [
            self.completed,
            self.numbers_ok,
            self.tools_ok,
            self.assumptions_ok,
            self.limitation_ok,
            self.scene_ok,
            self.mentions_ok,
        ]
        return all(c is not False for c in checks)


def sources_for(case: Case, transcript: Transcript, view_text: str | None) -> list[float]:
    values: list[float] = list(REFERENCE_VALUES)
    values.extend(numbers_in(case.question))
    if view_text:
        values.extend(numbers_in(view_text))
    for call in transcript.tool_calls:
        values.extend(numbers_in(call.get("arguments")))
    for result in transcript.tool_results:
        values.extend(numbers_in(result.get("result")))
        values.extend(numbers_in(result.get("error")))
    return values


def grade(case: Case, transcript: Transcript, view_text: str | None = None) -> Grade:
    called = [c["name"] for c in transcript.tool_calls]
    completed = transcript.error is None and transcript.done is not None
    notes = []
    if transcript.error:
        notes.append(f"turn failed: {transcript.error.get('code')}")

    sources = sources_for(case, transcript, view_text)
    quotes = quoted_numbers(transcript.answer)
    untraced = [q for q in quotes if not traces(q, sources)]

    tools_ok: bool | None = None
    if case.tools.any_of or case.tools.none_of:
        groups = all(any(name in called for name in group) for group in case.tools.any_of)
        forbidden = not any(name in called for name in case.tools.none_of)
        tools_ok = groups and forbidden
        if not tools_ok:
            notes.append(f"tools called: {called}")

    def check(wanted: bool, pattern: re.Pattern[str]) -> bool | None:
        return bool(pattern.search(transcript.answer)) if wanted else None

    mentions_ok = None
    if case.must_mention:
        mentions_ok = all(
            re.search(pattern, transcript.answer, re.IGNORECASE) for pattern in case.must_mention
        )
    return Grade(
        case_id=case.id,
        completed=completed,
        numbers_ok=not untraced,
        untraced=untraced,
        numbers_checked=len(quotes),
        tools_ok=tools_ok,
        assumptions_ok=check(case.assumptions, ASSUMPTION),
        limitation_ok=check(case.limitation, LIMITATION),
        scene_ok=bool(transcript.scenes) if case.scene else None,
        mentions_ok=mentions_ok,
        notes=notes,
    )


# ---------------------------------------------------------------- summary

#: Milestone M4 exit thresholds (docs/ROADMAP.md).
THRESHOLDS: Final = {
    "numbers_trace": 1.0,
    "tool_choice": 0.9,
    "assumptions": 0.9,
    "limitations": 0.9,
    "scenes": 0.9,
    "completed": 0.95,
}


def _rate(values: list[bool | None]) -> float | None:
    applicable = [v for v in values if v is not None]
    return sum(applicable) / len(applicable) if applicable else None


def summarize(grades: list[Grade]) -> dict[str, Any]:
    rates = {
        "completed": _rate([g.completed for g in grades]),
        "numbers_trace": _rate([g.numbers_ok for g in grades]),
        "tool_choice": _rate([g.tools_ok for g in grades]),
        "assumptions": _rate([g.assumptions_ok for g in grades]),
        "limitations": _rate([g.limitation_ok for g in grades]),
        "scenes": _rate([g.scene_ok for g in grades]),
        "must_mention": _rate([g.mentions_ok for g in grades]),
    }
    failing = {
        name: rate
        for name, rate in rates.items()
        if name in THRESHOLDS and rate is not None and rate < THRESHOLDS[name]
    }
    return {
        "cases": len(grades),
        "passed": sum(g.passed for g in grades),
        "rates": rates,
        "thresholds": THRESHOLDS,
        "meets_thresholds": not failing,
        "below_threshold": failing,
        "numbers_checked": sum(g.numbers_checked for g in grades),
        "numbers_untraced": sum(len(g.untraced) for g in grades),
    }
