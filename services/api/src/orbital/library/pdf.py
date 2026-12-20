"""Text and metadata from a PDF, extracted locally with pypdf (BSD license).

Identifiers are taken only where they belong to the paper itself. A PDF's
text also contains the arXiv ids and DOIs of the papers it cites, so:

- the arXiv id comes from the PDF's metadata (arXiv's own PDFs carry
  ``/arXivID``) or from arXiv's stamp line, ``arXiv:2508.03466v1 [astro-ph.EP]``;
- the DOI comes from the metadata (``/DOI``) or from a line at the top or
  bottom of the title page that starts with it (``DOI: 10.…``,
  ``https://doi.org/10.…``), never from running text.

Ids read from the text (the stamp line, a page's DOI line) are flagged, so an
import never refuses a file on their strength alone.

A PDF that yields almost no text is reported as having no text layer (a
scan); OCR is not done here.

Title, authors and year are best guesses, made in this order and shown to
the user as editable:

- title: the PDF's ``/Title`` as written if it reads like one (word
  processors fill it with "Proceedings Template - WORD" or a file name), else
  the largest text on the title page that reads like one, else the file name
  if it is made of words, else the first line that reads like one; text from
  the page loses a leading report number ("AAS 24-337") and a byline set in
  the same size ("By David F. Thom", "I M Walters, J F Baker");
- authors: ``/Author``, split at semicolons, " and ", and commas between full
  names, only if every name looks like a person's (it often holds the
  operator's account or "NASA_CASI");
- year: arXiv's stamp, else a date line on the title page ("June 1963"),
  else the creation date only when an authoring tool (LaTeX, Word, ...) made
  the file: a scanned report's creation date is the day it was scanned.
"""

from __future__ import annotations

import logging
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from pypdf import PageObject, PdfReader

logger = logging.getLogger(__name__)
# pypdf logs a warning for every repairable defect (bad xref offsets, fonts it
# can only partly decode); real papers are full of them and none is actionable.
# Failures that matter surface as exceptions and a "failed" text status.
logging.getLogger("pypdf").setLevel(logging.ERROR)

MAX_PAGES: Final = 2_000
MAX_TEXT_CHARS: Final = 5_000_000
#: Fewer visible characters than this per page (on average) means a scan.
MIN_CHARS_PER_PAGE: Final = 40

ARXIV_NEW: Final = r"\d{4}\.\d{4,5}"
ARXIV_OLD: Final = r"[a-z][a-z\-]+(?:\.[A-Z]{2})?/\d{7}"
_ARXIV_STAMP: Final = re.compile(
    rf"arXiv:\s*({ARXIV_NEW}|{ARXIV_OLD})(?:v\d+)?\s*\[[A-Za-z\-\.]+\]"
    r"(?:\s*\d{1,2}\s+[A-Z][a-z]{2}\s+(\d{4}))?"
)
_ARXIV_IN_URL: Final = re.compile(rf"arxiv\.org/abs/({ARXIV_NEW}|{ARXIV_OLD})")
_DOI: Final = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>]+)", re.IGNORECASE)
_YEAR_IN_DATE: Final = re.compile(r"D?:?(\d{4})")
_FILE_NAME: Final = re.compile(r"\.(docx?|dvi|tex|pdf|ps|indd|rtf|pptx?)$", re.IGNORECASE)
#: Text that fills a title's place but is not one.
_NOT_A_TITLE: Final = re.compile(
    r"^untitled\b|microsoft (word|powerpoint)|powerpoint presentation|^arxiv:|"
    r"proceedings template|template\s*[-\u2013]\s*word|"
    r"general disclaimer|^document\b|national aeronautics and space administration|"
    r"^(nasa )?technical( (note|memorandum|report|paper|translation)s?)?$|"
    r"^(abstract|introduction|contents|preface|foreword|acknowledge?ments?)$",
    re.IGNORECASE,
)
#: A paper number of a known series before the title on the same line:
#: "AAS 24-337 ...", "(Preprint) AAS 15-613", "AIAA 2023-1234", "IAC-19-C1.2.3".
_REPORT_PREFIX: Final = re.compile(
    r"^(?:(?i:\(?preprint\)?)\s*)?(?:(?:AAS|AIAA|IAC|IEPC)[\s-]+\d{2,4}(?:-[\w.]+)?\s+)+"
)
#: One person's name as a byline prints it: "David F. Thom", "J F Baker", "I M Shurmer*".
_NAME: Final = r"(?:[A-Z][a-z'\-]+|[A-Z]\.?)(?:\s+(?:[A-Z][a-z'\-]+|[A-Z]\.?)){1,3}[*\d]*"
_NAME_LIST: Final = re.compile(rf"^{_NAME}(?:\s*(?:,|\band\b|&)\s*{_NAME})+,?$")
_DOI_LINE: Final = re.compile(r"^\s*(?:doi\s*:?\s*|https?://(?:dx\.)?doi\.org/)10\.\d{4,9}/", re.I)
#: The notice NASA's Center for AeroSpace Information put before scanned reports.
_COVER_NOTICE: Final = re.compile(r"^\s*General Disclaimer", re.IGNORECASE)
_NOT_A_PERSON: Final = re.compile(
    r"[_\d@/\\]|\b(services?|computing|user|admin(istrator)?|owner|casi|corporation|"
    r"inc|ltd|llc|university|department|center|centre|office|library|laboratory|"
    r"nasa|microsoft|adobe|unknown)\b",
    re.IGNORECASE,
)
_MONTH: Final = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
    r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
)
_DATE: Final = re.compile(
    rf"\b{_MONTH}\s+(?:\d{{1,2}}(?:st|nd|rd|th)?,?\s+)?((?:19|20)\d\d)\b"
    rf"|\b\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH},?\s+((?:19|20)\d\d)\b",
    re.IGNORECASE,
)
#: Tools that author a document (its creation date is close to its own date).
_AUTHORING_TOOL: Final = re.compile(
    r"tex\b|latex|typst|microsoft.*(word|powerpoint)|pdfmaker|libreoffice|openoffice|"
    r"indesign|framemaker|pages|keynote",
    re.IGNORECASE,
)
#: Tools that scan or convert paper (its creation date is the scan's).
_SCAN_TOOL: Final = re.compile(r"capture|adlib|ocr|abbyy|scan|omnipage|readiris", re.IGNORECASE)


@dataclass
class PdfText:
    pages: int
    text: str
    #: extracted, no_text_layer or failed
    status: str
    title: str | None = None
    authors: list[str] = field(default_factory=list)
    year: int | None = None
    doi: str | None = None
    arxiv_id: str | None = None
    license: str | None = None
    #: The id was read from the page (stamp line, DOI line), not the metadata.
    arxiv_id_from_text: bool = False
    doi_from_text: bool = False


def normalize_doi(raw: str) -> str | None:
    """``https://doi.org/10.1/ABC.`` → ``10.1/abc`` (DOIs are case-insensitive)."""
    match = _DOI.search(raw)
    if match is None:
        return None
    return match.group(1).rstrip(".,;)]}").lower()


def _without_byline(text: str, authors: list[str]) -> str:
    """Drop the author line that shares a title's font size."""
    words = text.split()
    # An all-caps title runs into its mixed-case byline: "... SCHEME By David F. Thom",
    # "... MISSION I M Walters, J F Baker". Cut only where a byline follows.
    first_lower = next((i for i, w in enumerate(words) if any(c.islower() for c in w)), None)
    if first_lower is not None and first_lower >= 3:
        start = first_lower
        while start > 3 and re.fullmatch(r"[A-Z]\.?", words[start - 1]):  # initials: "I M"
            start -= 1
        rest = " ".join(words[start:])
        if re.match(r"by\b", rest, re.IGNORECASE) or _NAME_LIST.match(rest):
            text = " ".join(words[:start])
    for name in authors:  # "... Determination Analysis Sungpil Yoon"
        if text.endswith(f" {name}"):
            text = text.removesuffix(f" {name}").rstrip(" ,")
    return text


def _plausible_title(raw: str, authors: list[str], *, from_metadata: bool = False) -> str | None:
    """``raw`` cleaned up if it reads like a title, else None. A metadata title
    is taken as written: only text from the page loses a report number or byline."""
    text = " ".join(raw.split())
    if not from_metadata:
        text = _without_byline(_REPORT_PREFIX.sub("", text), authors)
    if not 12 <= len(text) <= 300 or _NOT_A_TITLE.search(text) or _FILE_NAME.search(text):
        return None
    if len(re.findall(r"[^\W\d_]{3,}", text)) < 2:
        return None
    visible = [c for c in text if not c.isspace()]
    if sum(c.isalpha() for c in visible) < 0.6 * len(visible):
        return None
    return text


def _text_by_size(page: PageObject) -> tuple[str, list[tuple[float, str]]]:
    """The page's text, and its runs of same-size text (largest first).

    A page set in a single size has no runs to offer: its title is left to
    the first line.
    """
    runs: list[list[Any]] = []

    def visit(text: str, cm: list[float], tm: list[float], _font: object, size: float) -> None:
        if not text.strip():
            if runs:
                runs[-1][1].append(text)
            return
        scale = math.hypot(tm[2], tm[3]) * math.hypot(cm[2], cm[3])
        bucket = round(size * scale * 2) / 2
        if runs and runs[-1][0] == bucket:
            runs[-1][1].append(text)
        else:
            runs.append([bucket, [text]])

    text = page.extract_text(visitor_text=visit) or ""
    blocks = [(size, " ".join("".join(parts).split())) for size, parts in runs]
    if len({size for size, _ in blocks}) < 2:
        return text, []
    # Stable sort: among equal sizes, the earlier text comes first.
    return text, sorted(blocks, key=lambda block: -block[0])


def _title(
    meta_title: str | None,
    blocks: list[tuple[float, str]],
    title_page: str,
    file_name: str,
    authors: list[str],
    scanned: bool,
) -> str:
    stem = re.sub(r"[_\s]+", " ", _FILE_NAME.sub("", file_name))
    named = [stem] if len(re.findall(r"[^\W\d_]{2,}", stem)) >= 3 else []
    lines = [
        line for line in title_page.splitlines() if not line.lower().startswith(("arxiv:", "http"))
    ]
    # A scan's text is OCR, often garbled: a file name made of words is safer.
    metadata = _plausible_title(meta_title or "", authors, from_metadata=True)
    if metadata:
        return metadata
    candidates = [
        *(named if scanned else []),
        *(text for _, text in blocks),
        *([] if scanned else named),
        *lines,
    ]
    for candidate in candidates:
        title = _plausible_title(candidate, authors)
        if title:
            return title
    return file_name


def _authors(meta_author: str | None) -> list[str]:
    if not meta_author:
        return []
    names: list[str] = []
    for part in re.split(r";|\s+and\s+", meta_author):
        pieces = [" ".join(p.split()) for p in part.split(",") if p.strip()]
        # "John Smith, Jane Doe" is two people; "Smith, John" and "John Smith, Jr." are one.
        if len(pieces) > 1 and all(len(p.split()) >= 2 for p in pieces):
            names += pieces
        elif pieces:
            names.append(", ".join(pieces))
    if any(_NOT_A_PERSON.search(n) or len(n.split()) > 5 for n in names):
        return []
    return names


def _tools(meta: dict[str, str]) -> str:
    return f"{meta.get('/Creator', '')} {meta.get('/Producer', '')}"


def _year(stamp_year: int | None, title_page: str, meta: dict[str, str]) -> int | None:
    if stamp_year:
        return stamp_year
    for line in title_page.splitlines()[:80]:
        match = _DATE.search(line) if len(line.strip()) <= 60 else None
        if match:
            return int(match.group(1) or match.group(2))
    if _AUTHORING_TOOL.search(_tools(meta)) and not _SCAN_TOOL.search(_tools(meta)):
        match = _YEAR_IN_DATE.match(meta.get("/CreationDate", ""))
        if match and 1900 <= int(match.group(1)) <= 2100:
            return int(match.group(1))
    return None


def extract_pdf(path: Path, fallback_title: str) -> PdfText:
    """Read a PDF; never raises for a broken file (its status is ``failed``)."""
    try:
        reader = PdfReader(path, strict=False)
        meta: dict[str, object] = dict(reader.metadata or {})
        pages = len(reader.pages)
        chunks: list[str] = []
        sized: list[list[tuple[float, str]]] = []
        total = 0
        for index, page in enumerate(reader.pages[:MAX_PAGES]):
            if index < 2:  # the title page, or the page after NASA's cover notice
                text, blocks = _text_by_size(page)
                sized.append(blocks)
            else:
                text = page.extract_text() or ""
            chunks.append(text)
            total += len(text)
            if total >= MAX_TEXT_CHARS:
                break
        text = "\n".join(chunks)[:MAX_TEXT_CHARS]
    except Exception as error:
        logger.warning("could not read PDF %s: %s", path.name, error)
        return PdfText(pages=0, text="", status="failed", title=fallback_title)

    visible = len("".join(text.split()))
    status = "extracted" if visible >= MIN_CHARS_PER_PAGE * max(pages, 1) else "no_text_layer"

    first_page = chunks[0] if chunks else ""
    title_index = 1 if len(chunks) > 1 and _COVER_NOTICE.match(first_page) else 0
    title_page = chunks[title_index] if chunks else ""
    meta_str = {str(k): str(v) for k, v in meta.items()}

    meta_arxiv = meta_str.get("/arXivID", "")
    in_meta = _ARXIV_IN_URL.search(meta_arxiv) or _ARXIV_STAMP.search(meta_arxiv)
    stamp = _ARXIV_STAMP.search(first_page)
    arxiv_id = in_meta.group(1) if in_meta else (stamp.group(1) if stamp else None)
    arxiv_from_text = in_meta is None and arxiv_id is not None
    stamp_year = int(stamp.group(2)) if stamp and stamp.group(2) else None

    doi = normalize_doi(meta_str.get("/DOI", ""))
    doi_from_text = False
    if doi is None:
        lines = title_page.splitlines()
        for line in [*lines[:15], *lines[-15:]]:
            if _DOI_LINE.match(line):
                doi, doi_from_text = normalize_doi(line), True
                break
    if doi and doi.startswith("10.48550/arxiv."):
        # arXiv's own DOI duplicates the arXiv id; keep it only as an id.
        if arxiv_id is None:
            arxiv_id, arxiv_from_text = doi.removeprefix("10.48550/arxiv."), doi_from_text
        doi, doi_from_text = None, False

    license_url = meta_str.get("/License", "").strip() or None
    blocks = sized[title_index] if title_index < len(sized) else []
    authors = _authors(meta_str.get("/Author"))
    return PdfText(
        pages=pages,
        text=text,
        status=status,
        title=_title(
            meta_str.get("/Title"),
            blocks,
            title_page,
            fallback_title,
            authors,
            scanned=bool(_SCAN_TOOL.search(_tools(meta_str))),
        ),
        authors=authors,
        year=_year(stamp_year, title_page, meta_str),
        doi=doi,
        arxiv_id=arxiv_id,
        license=license_url,
        arxiv_id_from_text=arxiv_from_text,
        doi_from_text=doi_from_text,
    )
