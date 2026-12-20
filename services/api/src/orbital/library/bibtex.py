"""BibTeX entries for papers in the library.

arXiv preprints are ``@misc`` with the ``eprint`` fields arXiv recommends,
NASA reports ``@techreport``, journal papers ``@article`` (when a venue is
known), and anything else ``@misc``. Keys look like ``barker1964application``
and are made unique within one export. Text is escaped for LaTeX, and titles
are braced so that capitals survive the bibliography style.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from typing import Final

from orbital.library.store import Paper

_LATEX_SPECIAL: Final = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}
_STOPWORDS: Final = frozenset({"a", "an", "the", "on", "of", "for", "and", "in", "to", "with"})


def escape(text: str) -> str:
    return "".join(_LATEX_SPECIAL.get(c, c) for c in " ".join(text.split()))


def _ascii(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", folded.lower())


def _last_name(author: str) -> str:
    if "," in author:
        return author.split(",", 1)[0]
    parts = author.split()
    return parts[-1] if parts else ""


def base_key(paper: Paper) -> str:
    who = _ascii(_last_name(paper.authors[0])) if paper.authors else "anon"
    words = [w for w in re.findall(r"[A-Za-z0-9]+", paper.title) if w.lower() not in _STOPWORDS]
    what = _ascii(words[0]) if words else "paper"
    return f"{who or 'anon'}{paper.year or ''}{what}"


def entry(paper: Paper, key: str) -> str:
    fields: list[tuple[str, str]] = [("title", "{" + escape(paper.title) + "}")]
    if paper.authors:
        fields.append(("author", " and ".join(escape(a) for a in paper.authors)))
    if paper.year:
        fields.append(("year", str(paper.year)))
    if paper.arxiv_id:
        kind = "misc"
        fields += [("eprint", paper.arxiv_id), ("archivePrefix", "arXiv")]
    elif paper.source == "ntrs":
        kind = "techreport"
        fields.append(("institution", "NASA"))
        if paper.report_number:
            fields.append(("number", escape(paper.report_number)))
    elif paper.venue:
        kind = "article"
    else:
        kind = "misc"
    if paper.venue:
        fields.append(("journal" if kind == "article" else "howpublished", escape(paper.venue)))
    if paper.doi:
        fields.append(("doi", paper.doi))
    if paper.source_url:
        fields.append(("url", paper.source_url))
    body = ",\n".join(f"  {name} = {{{value}}}" for name, value in fields)
    return f"@{kind}{{{key},\n{body}\n}}\n"


def export(papers: Iterable[Paper]) -> str:
    seen: dict[str, int] = {}
    entries = []
    for paper in papers:
        key = base_key(paper)
        count = seen.get(key, 0)
        seen[key] = count + 1
        if count:
            key = f"{key}{chr(ord('a') + count - 1) if count <= 26 else count}"
        entries.append(entry(paper, key))
    return "\n".join(entries)
