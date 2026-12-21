"""Small pieces of Markdown and CSV, with everything from outside escaped."""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from typing import Final

from orbital.figures.marks import number
from orbital.library.store import Paper

_SPECIAL: Final = re.compile(r"([\\`*_\[\]<>|#~$])")


def escape(text: str) -> str:
    """Text as it reads: one line, no character with a meaning in Markdown or HTML."""
    return _SPECIAL.sub(r"\\\1", " ".join(text.split())).replace("&", "&amp;")


def link(url: str) -> str:
    """An address as a link when it is one a reader may follow, else as text."""
    if re.fullmatch(r"https?://[^\s<>]+", url):
        return f"<{url}>"
    return escape(url)


def table(head: Sequence[str], rows: Iterable[Sequence[str]], left: int = 1) -> str:
    """A table; the first ``left`` columns read from the left, the numbers from the right."""
    marks = [":--" if k < left else "--:" for k in range(len(head))]
    lines = [head, marks, *rows]
    return "\n".join("| " + " | ".join(line) + " |" for line in lines)


def bullets(items: Iterable[str]) -> str:
    return "\n".join(f"- {item}" for item in items)


def csv_text(head: Sequence[str], rows: Iterable[Sequence[object]]) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(head)
    writer.writerows(["" if v is None else v for v in row] for row in rows)
    return out.getvalue().encode()


def fixed(value: float | None, decimals: int) -> str:
    """A number for CSV: fixed decimals, ASCII, and no negative zero."""
    if value is None:
        return ""
    text = f"{value:.{decimals}f}"
    return text[1:] if text.startswith("-") and float(text) == 0 else text


def utc(value: datetime | float, seconds: bool = False) -> str:
    """ "2026-12-20 18:00 UTC"."""
    t = value if isinstance(value, datetime) else datetime.fromtimestamp(value, UTC)
    return f"{t.astimezone(UTC):{'%Y-%m-%d %H:%M:%S' if seconds else '%Y-%m-%d %H:%M'}} UTC"


def iso(value: datetime | None) -> str:
    return "" if value is None else f"{value.astimezone(UTC):%Y-%m-%dT%H:%M:%SZ}"


def reference(paper: Paper, key: str) -> str:
    """One entry of the reference list; ``key`` finds it in references.bib."""
    parts: list[str] = []
    if paper.authors:
        shown = paper.authors if len(paper.authors) <= 6 else [*paper.authors[:5], "et al."]
        parts.append(escape(", ".join(shown)))
    parts.append(f"({paper.year})" if paper.year else "(no date)")
    text = " ".join(parts) + f". *{escape(paper.title)}*."
    where = [paper.venue, paper.report_number]
    if any(where):
        text += " " + escape(", ".join(w for w in where if w)) + "."
    if paper.doi:
        text += " " + link(f"https://doi.org/{paper.doi}")
    elif paper.arxiv_id:
        text += " " + link(f"https://arxiv.org/abs/{paper.arxiv_id}")
    elif paper.source_url:
        text += " " + link(paper.source_url)
    return f"{text} (`{key}`)"


__all__ = [
    "bullets",
    "csv_text",
    "escape",
    "fixed",
    "iso",
    "link",
    "number",
    "reference",
    "table",
    "utc",
]
