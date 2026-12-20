"""arXiv and NASA NTRS: query URLs and response parsing (no network here).

Requests go through ``orbital.ingest.Downloader``, which applies each
source's rules; this module only builds URLs and reads responses. The
response shapes are pinned by real responses in ``tests/fixtures``.
"""

from __future__ import annotations

import html
import html.entities
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Any, Final
from urllib.parse import quote, urlencode

from orbital.library.pdf import ARXIV_NEW, ARXIV_OLD, normalize_doi

ARXIV_API: Final = "https://export.arxiv.org/api/query"
NTRS_API: Final = "https://ntrs.nasa.gov/api/citations"
_ATOM: Final = {
    "atom": "http://www.w3.org/2005/Atom",
    "arxiv": "http://arxiv.org/schemas/atom",
    "opensearch": "http://a9.com/-/spec/opensearch/1.1/",
}
_ARXIV_ID: Final = re.compile(rf"({ARXIV_NEW}|{ARXIV_OLD})(v(\d+))?")
#: Words arXiv's search does not index: as required terms they match nothing
#: ("hohmann and transfer" found 0 papers, "hohmann transfer" 26).
ARXIV_STOPWORDS: Final = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "but",
        "by",
        "for",
        "if",
        "in",
        "into",
        "is",
        "it",
        "no",
        "not",
        "of",
        "on",
        "or",
        "such",
        "that",
        "the",
        "their",
        "then",
        "there",
        "these",
        "they",
        "this",
        "to",
        "was",
        "will",
        "with",
    }
)
#: NTRS writes some symbols as images: <img src='delta.gif'>.
_SYMBOL_IMAGE: Final = re.compile(r"<img\b[^<>]*?src=['\"]?(?:[^'\"<>]*/)?(\w+)\.gif[^<>]*>", re.I)
_SYMBOLS: Final = {"delta": "\u0394"}  # delta-v is written with a capital delta
_HTML_TAG: Final = re.compile(
    r"</?(?:img|sub|sup|i|b|em|strong|br|p|span|a|div|font|u|small)\b[^<>]*>", re.I
)

#: NTRS copyright determinations, in words. Unknown values are shown as given.
NTRS_COPYRIGHT: Final = {
    "GOV_PUBLIC_USE_PERMITTED": "U.S. Government work: public use permitted.",
    "PUBLIC_USE_PERMITTED": "Public use permitted.",
    "OTHER": "Copyright may apply (for example, a journal's); check before reusing.",
}


class SourceError(Exception):
    """A source answered with something ORBITAL cannot read, or an error."""


def _words(text: str) -> list[str]:
    return [" ".join(re.findall(r"\w+", p or w)) for p, w in re.findall(r'"([^"]*)"?|(\S+)', text)]


def _plain(text: str) -> str:
    """NTRS text without HTML: symbol images become their symbols, tags go."""

    def symbol(match: re.Match[str]) -> str:
        name = match.group(1)
        code = html.entities.name2codepoint.get(name) or html.entities.name2codepoint.get(
            name.lower()
        )
        return _SYMBOLS.get(name.lower()) or (chr(code) if code else "")

    return " ".join(html.unescape(_HTML_TAG.sub("", _SYMBOL_IMAGE.sub(symbol, text))).split())


# ---------------------------------------------------------------- arXiv


@dataclass
class ArxivEntry:
    arxiv_id: str
    version: int | None
    title: str
    abstract: str
    authors: list[str]
    published: str | None  # ISO date
    year: int | None
    doi: str | None
    journal_ref: str | None
    primary_category: str | None
    abs_url: str
    pdf_url: str


def arxiv_id(text: str) -> str | None:
    """``arXiv:2401.01234v2``, ``https://arxiv.org/abs/2401.01234`` → ``2401.01234``."""
    match = _ARXIV_ID.search(text.strip())
    return match.group(1) if match else None


def arxiv_search_url(query: str, max_results: int = 20) -> str:
    """All words and phrases must match, in any field; best matches first."""
    words = [t for t in _words(query) if t]
    # Common words are dropped, except inside a quoted phrase.
    terms = [t for t in words if " " in t or t.lower() not in ARXIV_STOPWORDS]
    if not terms:
        raise ValueError(
            "an arXiv search needs at least one word other than common words like 'the'"
            if words
            else "an arXiv search needs at least one word"
        )
    search = " AND ".join(f'all:"{t}"' if " " in t else f"all:{t}" for t in terms)
    params = {
        "search_query": search,
        "start": 0,
        "max_results": max(1, min(max_results, 100)),
        "sortBy": "relevance",
    }
    return f"{ARXIV_API}?{urlencode(params, quote_via=quote)}"


def arxiv_ids_url(ids: list[str]) -> str:
    return f"{ARXIV_API}?{urlencode({'id_list': ','.join(ids), 'max_results': len(ids)})}"


def _text(element: ET.Element | None) -> str:
    return " ".join((element.text or "").split()) if element is not None else ""


def parse_arxiv_feed(content: bytes) -> tuple[list[ArxivEntry], int]:
    try:
        root = ET.fromstring(content)
    except ET.ParseError as error:
        raise SourceError(f"arXiv sent a response that is not Atom XML ({error})") from error
    total_text = _text(root.find("opensearch:totalResults", _ATOM))
    entries = []
    for node in root.findall("atom:entry", _ATOM):
        entry_id = _text(node.find("atom:id", _ATOM))
        if "/api/errors" in entry_id:
            raise SourceError(f"arXiv: {_text(node.find('atom:summary', _ATOM))}")
        match = _ARXIV_ID.search(entry_id)
        if not match:
            continue
        published = _text(node.find("atom:published", _ATOM))[:10] or None
        pdf_url = f"https://arxiv.org/pdf/{match.group(0)}"
        for link in node.findall("atom:link", _ATOM):
            if link.get("title") == "pdf" and link.get("href"):
                pdf_url = str(link.get("href")).replace("http://", "https://", 1)
        category = node.find("arxiv:primary_category", _ATOM)
        entries.append(
            ArxivEntry(
                arxiv_id=match.group(1),
                version=int(match.group(3)) if match.group(3) else None,
                title=_text(node.find("atom:title", _ATOM)),
                abstract=_text(node.find("atom:summary", _ATOM)),
                authors=[
                    _text(a.find("atom:name", _ATOM)) for a in node.findall("atom:author", _ATOM)
                ],
                published=published,
                year=int(published[:4]) if published else None,
                doi=normalize_doi(_text(node.find("arxiv:doi", _ATOM))),
                journal_ref=_text(node.find("arxiv:journal_ref", _ATOM)) or None,
                primary_category=category.get("term") if category is not None else None,
                abs_url=f"https://arxiv.org/abs/{match.group(1)}",
                pdf_url=pdf_url,
            )
        )
    return entries, int(total_text) if total_text.isdigit() else len(entries)


# ---------------------------------------------------------------- NASA NTRS


@dataclass
class NtrsRecord:
    ntrs_id: str
    title: str
    abstract: str
    authors: list[str]
    published: str | None
    year: int | None
    venue: str | None
    report_number: str | None
    doi: str | None
    copyright: str
    sti_type: str | None
    citation_url: str
    pdf_url: str | None
    fulltext_url: str | None
    keywords: list[str] = field(default_factory=list)


def ntrs_search_url(query: str, size: int = 20) -> str:
    terms = [t for t in _words(query) if t]
    if not terms:
        raise ValueError("an NTRS search needs at least one word")
    q = " ".join(f'"{t}"' if " " in t else t for t in terms)
    return f"{NTRS_API}/search?{urlencode({'q': q, 'page.size': max(1, min(size, 100))})}"


def ntrs_record_url(ntrs_id: str) -> str:
    if not ntrs_id.isdigit():
        raise ValueError(f"an NTRS id is a number, not {ntrs_id!r}")
    return f"{NTRS_API}/{ntrs_id}"


def ntrs_copyright(record: dict[str, Any]) -> str:
    determination = str((record.get("copyright") or {}).get("determinationType") or "NOT_SET")
    words = NTRS_COPYRIGHT.get(determination, "Check the record's copyright before reusing.")
    return f"{words} (NTRS: {determination})"


def parse_ntrs_record(record: dict[str, Any]) -> NtrsRecord:
    try:
        ntrs_id = str(record["id"])
        title = _plain(str(record["title"]))
    except KeyError as error:
        raise SourceError(f"NTRS record without {error}") from error
    authors = [
        " ".join(str(a["meta"]["author"]["name"]).split())
        for a in sorted(record.get("authorAffiliations") or [], key=lambda a: a.get("sequence", 0))
        if a.get("meta", {}).get("author", {}).get("name")
    ]
    publications = record.get("publications") or []
    published = None
    venue = None
    doi = None
    for publication in publications:
        published = published or (str(publication.get("publicationDate") or "")[:10] or None)
        venue = venue or publication.get("publicationName")
        doi = doi or normalize_doi(str(publication.get("doi") or ""))
    reports = [
        str(r) for r in record.get("otherReportNumbers") or [] if not str(r).startswith("Report")
    ]
    pdf_url = fulltext_url = None
    for download in record.get("downloads") or []:
        links = download.get("links") or {}
        if links.get("pdf") and pdf_url is None:
            pdf_url = f"https://ntrs.nasa.gov{links['pdf']}"
        if links.get("fulltext") and fulltext_url is None:
            fulltext_url = f"https://ntrs.nasa.gov{links['fulltext']}"
    return NtrsRecord(
        ntrs_id=ntrs_id,
        title=title,
        abstract=_plain(str(record.get("abstract") or "")),
        authors=authors,
        published=published,
        year=int(published[:4]) if published else None,
        venue=str(venue) if venue else None,
        report_number=reports[0] if reports else None,
        doi=doi,
        copyright=ntrs_copyright(record),
        sti_type=record.get("stiTypeDetails"),
        citation_url=f"https://ntrs.nasa.gov/citations/{ntrs_id}",
        pdf_url=pdf_url,
        fulltext_url=fulltext_url,
        keywords=[str(k) for k in record.get("keywords") or []],
    )


def _json(content: bytes, what: str) -> Any:
    try:
        return json.loads(content)
    except ValueError as error:
        raise SourceError(f"NTRS sent a {what} that is not JSON") from error


def parse_ntrs_search(content: bytes) -> tuple[list[NtrsRecord], int]:
    data = _json(content, "search result")
    records = [
        parse_ntrs_record(r) for r in data.get("results") or [] if r.get("distribution") == "PUBLIC"
    ]
    total = (data.get("stats") or {}).get("total")
    return records, int(total) if isinstance(total, int) else len(records)


def parse_ntrs_citation(content: bytes) -> NtrsRecord:
    record = _json(content, "record")
    if record.get("distribution") not in (None, "PUBLIC"):
        raise SourceError("this NTRS record is not public")
    return parse_ntrs_record(record)
