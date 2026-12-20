"""The paper library: search, read and edit papers; import from a file, arXiv or NTRS.

Imports from arXiv and NTRS go through the download layer, so each source's
rules apply (a refusal is HTTP 429 with ``Retry-After``). Errors use the
API's format, ``{"detail": [{"type", "loc", "msg"}]}``.

PDFs are served to this app's user only. arXiv allows its e-prints for
personal research use and forbids serving them from a server, so a public
deployment must set ``ORBITAL_SERVE_PDFS=0``.

Requests a browser marks as coming from another site (``Sec-Fetch-Site``, or
an ``Origin`` that is not this host) are refused, so a web page elsewhere
cannot add papers, change them, or make ORBITAL download from a source.
"""

from __future__ import annotations

import math
import os
import re
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from orbital.api.sources import Database
from orbital.ingest import DisallowedURL, Downloader, FetchFailed, Refused
from orbital.library import bibtex
from orbital.library.importers import (
    MAX_PDF_BYTES,
    ImportResult,
    import_arxiv,
    import_local_pdf,
    import_ntrs,
    search_arxiv,
    search_ntrs,
)
from orbital.library.pdf import normalize_doi
from orbital.library.sources import SourceError
from orbital.library.store import MAX_NOTES_CHARS, Filters, Hit, Library, Paper
from orbital.storage import connect, database_path


def _same_site_only(request: Request) -> None:
    """Refuse what a browser sends on behalf of another site."""
    fetch_site = request.headers.get("sec-fetch-site")
    origin = request.headers.get("origin")
    foreign_origin = origin is not None and urlsplit(origin).netloc != request.headers.get("host")
    if fetch_site in {"cross-site", "same-site"} or foreign_origin:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            [{"type": "cross_site", "loc": [], "msg": "Requests from other sites are refused."}],
        )


router = APIRouter(prefix="/v1/library", tags=["library"], dependencies=[Depends(_same_site_only)])

SourceName = Literal["local", "arxiv", "ntrs"]
TextStatus = Literal["extracted", "no_text_layer", "no_text", "failed"]


# ---------------------------------------------------------------- models


class Segment(BaseModel):
    text: str
    match: bool = Field(description="True for words that matched the query.")


class PaperSummary(BaseModel):
    id: int
    title: str
    authors: list[str]
    year: int | None
    source: SourceName
    venue: str | None
    tags: list[str]
    has_pdf: bool
    text_status: TextStatus
    snippet: list[Segment] = Field(description="Matching passage, or the abstract's start.")


class SearchResponse(BaseModel):
    papers: list[PaperSummary]
    total: int
    limit: int
    offset: int


class PaperDetail(BaseModel):
    id: int
    title: str
    authors: list[str]
    tags: list[str]
    abstract: str | None
    year: int | None
    published: str | None
    venue: str | None
    doi: str | None
    doi_url: str | None
    arxiv_id: str | None
    ntrs_id: str | None
    report_number: str | None
    source: SourceName
    source_url: str | None
    has_pdf: bool
    pages: int | None
    text_status: TextStatus
    text_source: str | None
    license: str | None
    copyright: str | None
    notes: str
    added_at: datetime
    updated_at: datetime
    fetch_id: int | None = Field(description="The download the metadata came from (/v1/fetches).")


Tag = Annotated[str, StringConstraints(min_length=1, max_length=40)]


class PaperUpdate(BaseModel):
    """Only the fields present are changed; ``year: null`` clears the year."""

    model_config = ConfigDict(extra="forbid")

    title: Annotated[str, StringConstraints(min_length=1, max_length=500)] | None = None
    authors: Annotated[list[str], Field(max_length=200)] | None = None
    year: Annotated[int, Field(ge=1600, le=2200)] | None = None
    doi: Annotated[str, StringConstraints(max_length=200)] | None = None
    venue: Annotated[str, StringConstraints(max_length=300)] | None = None
    notes: Annotated[str, StringConstraints(max_length=MAX_NOTES_CHARS)] | None = None
    tags: Annotated[list[Tag], Field(max_length=50)] | None = None


class TagCount(BaseModel):
    tag: str
    count: int


class LibraryStats(BaseModel):
    total: int
    by_source: dict[str, int]
    year_min: int | None
    year_max: int | None
    tags: list[TagCount]


class ImportResponse(BaseModel):
    paper_id: int
    created: bool = Field(description="False when the paper was already in the library.")
    message: str


class ArxivCandidate(BaseModel):
    arxiv_id: str
    title: str
    authors: list[str]
    year: int | None
    abstract: str
    primary_category: str | None
    abs_url: str
    in_library: int | None = Field(description="The paper's id if it is already here.")
    in_library_has_pdf: bool = Field(
        False, description="Whether the paper already here has its PDF (else importing adds it)."
    )


class ArxivSearchResponse(BaseModel):
    results: list[ArxivCandidate]
    total: int


class NtrsCandidate(BaseModel):
    ntrs_id: str
    title: str
    authors: list[str]
    year: int | None
    abstract: str
    venue: str | None
    report_number: str | None
    citation_url: str
    has_pdf: bool
    has_fulltext: bool
    copyright: str
    in_library: int | None
    in_library_has_pdf: bool = False


class NtrsSearchResponse(BaseModel):
    results: list[NtrsCandidate]
    total: int


class ArxivImport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    arxiv_id: Annotated[str, StringConstraints(min_length=4, max_length=64)]
    with_pdf: bool = True


class NtrsImport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ntrs_id: Annotated[str, StringConstraints(pattern=r"^\d{6,14}$")]
    with_pdf: bool = True


# ---------------------------------------------------------------- helpers


def _problem(
    status_code: int, code: str, message: str, headers: dict[str, str] | None = None
) -> HTTPException:
    return HTTPException(status_code, [{"type": code, "loc": [], "msg": message}], headers=headers)


def _when(seconds: float) -> datetime:
    return datetime.fromtimestamp(seconds, UTC)


def _summary(hit: Hit) -> PaperSummary:
    p = hit.paper
    return PaperSummary(
        id=p.id,
        title=p.title,
        authors=p.authors,
        year=p.year,
        source=p.source,  # type: ignore[arg-type]
        venue=p.venue,
        tags=p.tags,
        has_pdf=p.pdf_path is not None,
        text_status=p.text_status,  # type: ignore[arg-type]
        snippet=[Segment(text=s.text, match=s.match) for s in hit.snippet],
    )


def _detail(p: Paper) -> PaperDetail:
    return PaperDetail(
        id=p.id,
        title=p.title,
        authors=p.authors,
        tags=p.tags,
        abstract=p.abstract,
        year=p.year,
        published=p.published,
        venue=p.venue,
        doi=p.doi,
        doi_url=f"https://doi.org/{p.doi}" if p.doi else None,
        arxiv_id=p.arxiv_id,
        ntrs_id=p.ntrs_id,
        report_number=p.report_number,
        source=p.source,  # type: ignore[arg-type]
        source_url=p.source_url,
        has_pdf=p.pdf_path is not None,
        pages=p.pages,
        text_status=p.text_status,  # type: ignore[arg-type]
        text_source=p.text_source,
        license=p.license,
        copyright=p.copyright,
        notes=p.notes,
        added_at=_when(p.added_at),
        updated_at=_when(p.updated_at),
        fetch_id=p.fetch_id,
    )


def _library(request: Request, conn: Database) -> Library:
    return Library(conn, request.app.state.data_dir)


def _downloader(request: Request, conn: Database) -> Downloader:
    state = request.app.state
    return Downloader(
        conn,
        state.data_dir,
        transport=getattr(state, "transport", None),
        sleep=getattr(state, "sleep", None) or time.sleep,
    )


def _source_errors(error: Exception) -> HTTPException:
    if isinstance(error, Refused):
        wait = max(1, math.ceil(error.retry_at - time.time()))
        return _problem(429, "source_refused", str(error), {"Retry-After": str(wait)})
    if isinstance(error, DisallowedURL):
        return _problem(400, "disallowed_url", str(error))
    if isinstance(error, FetchFailed):
        return _problem(502, "source_failed", str(error))
    if isinstance(error, SourceError):
        return _problem(502, "source_error", str(error))
    return _problem(422, "invalid_input", str(error))


def _has_pdf(library: Library, paper_id: int | None) -> bool:
    paper = library.get(paper_id) if paper_id is not None else None
    return paper is not None and paper.pdf_path is not None


def _imported(result: ImportResult, response: Response) -> ImportResponse:
    response.status_code = status.HTTP_201_CREATED if result.created else status.HTTP_200_OK
    return ImportResponse(paper_id=result.paper_id, created=result.created, message=result.message)


def _filters(
    year_from: int | None,
    year_to: int | None,
    source: str | None,
    tag: str | None,
    author: str | None,
) -> Filters:
    return Filters(year_from=year_from, year_to=year_to, source=source, tag=tag, author=author)


YearFrom = Annotated[int | None, Query(ge=1600, le=2200)]
YearTo = Annotated[int | None, Query(ge=1600, le=2200)]
SourceFilter = Annotated[SourceName | None, Query()]
TagFilter = Annotated[str | None, Query(max_length=40)]
AuthorFilter = Annotated[str | None, Query(max_length=100)]

_PROBLEMS: dict[int | str, dict[str, object]] = {
    429: {"description": "The source's rules forbid a request now (see Retry-After)."},
    502: {"description": "The source failed or answered with something unreadable."},
}


# ---------------------------------------------------------------- papers


@router.get(
    "/papers",
    operation_id="searchPapers",
    summary="Search the library",
    response_model=SearchResponse,
)
def search_papers(
    request: Request,
    conn: Database,
    q: Annotated[str, Query(max_length=500, description='Words and "phrases".')] = "",
    year_from: YearFrom = None,
    year_to: YearTo = None,
    source: SourceFilter = None,
    tag: TagFilter = None,
    author: AuthorFilter = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SearchResponse:
    hits, total = _library(request, conn).search(
        q, _filters(year_from, year_to, source, tag, author), limit, offset
    )
    return SearchResponse(
        papers=[_summary(h) for h in hits], total=total, limit=limit, offset=offset
    )


@router.get(
    "/stats",
    operation_id="libraryStats",
    summary="Library counts and tags",
    response_model=LibraryStats,
)
def library_stats(request: Request, conn: Database) -> LibraryStats:
    library = _library(request, conn)
    return LibraryStats(
        **library.stats(), tags=[TagCount(tag=t, count=n) for t, n in library.tags()]
    )


def _get(library: Library, paper_id: int) -> Paper:
    paper = library.get(paper_id)
    if paper is None:
        raise _problem(404, "not_found", f"There is no paper {paper_id} in the library.")
    return paper


@router.get(
    "/papers/{paper_id}", operation_id="getPaper", summary="One paper", response_model=PaperDetail
)
def get_paper(paper_id: int, request: Request, conn: Database) -> PaperDetail:
    return _detail(_get(_library(request, conn), paper_id))


@router.patch(
    "/papers/{paper_id}",
    operation_id="updatePaper",
    summary="Edit a paper",
    response_model=PaperDetail,
)
def update_paper(paper_id: int, body: PaperUpdate, request: Request, conn: Database) -> PaperDetail:
    library = _library(request, conn)
    _get(library, paper_id)
    sent = body.model_fields_set
    doi = body.doi
    if doi:  # "https://doi.org/10.1/ABC" → "10.1/abc"; "" clears the DOI
        doi = normalize_doi(doi)
        if doi is None:
            raise _problem(422, "invalid_doi", f"{body.doi!r} is not a DOI (10.xxxx/...).")
        other = library.find_duplicate(doi=doi)
        if other and other[0] != paper_id:
            raise _problem(409, "duplicate_doi", f"Paper {other[0]} already has the DOI {doi}.")
    updated = library.update(
        paper_id,
        title=body.title,
        authors=body.authors,
        year=body.year,
        clear_year="year" in sent and body.year is None,
        doi=doi,
        venue=body.venue,
        notes=body.notes,
        tags=body.tags,
    )
    assert updated is not None
    return _detail(updated)


@router.delete(
    "/papers/{paper_id}", operation_id="deletePaper", summary="Remove a paper", status_code=204
)
def delete_paper(paper_id: int, request: Request, conn: Database) -> Response:
    if not _library(request, conn).delete(paper_id):
        raise _problem(404, "not_found", f"There is no paper {paper_id} in the library.")
    return Response(status_code=204)


def _filename(title: str) -> str:
    return (re.sub(r"[^A-Za-z0-9]+", "-", title).strip("-")[:80] or "paper") + ".pdf"


@router.get(
    "/papers/{paper_id}/pdf",
    operation_id="getPaperPdf",
    summary="The paper's PDF (this app's user only)",
    response_class=FileResponse,
    responses={200: {"content": {"application/pdf": {}}}},
)
def get_paper_pdf(paper_id: int, request: Request, conn: Database) -> FileResponse:
    if os.environ.get("ORBITAL_SERVE_PDFS", "1").strip() in {"0", "false", "no"}:
        raise _problem(403, "pdfs_not_served", "This ORBITAL does not serve PDFs.")
    paper = _get(_library(request, conn), paper_id)
    path = request.app.state.data_dir / paper.pdf_path if paper.pdf_path else None
    if path is None or not path.exists():
        raise _problem(404, "no_pdf", "This paper has no PDF in the library.")
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=_filename(paper.title),
        content_disposition_type="inline",
        headers={"Cache-Control": "private, no-store"},
    )


@router.get(
    "/export.bib",
    operation_id="exportBibtex",
    summary="BibTeX for the given papers, or for every paper matching the filters",
    response_class=PlainTextResponse,
    responses={200: {"content": {"application/x-bibtex": {}}}},
)
def export_bibtex(
    request: Request,
    conn: Database,
    ids: Annotated[
        str | None, Query(pattern=r"^\d+(,\d+)*$", description="Comma-separated ids.")
    ] = None,
    q: Annotated[str, Query(max_length=500)] = "",
    year_from: YearFrom = None,
    year_to: YearTo = None,
    source: SourceFilter = None,
    tag: TagFilter = None,
    author: AuthorFilter = None,
) -> PlainTextResponse:
    library = _library(request, conn)
    if ids:
        papers = [p for p in (library.get(int(i)) for i in ids.split(",")) if p is not None]
    else:
        hits, _ = library.search(q, _filters(year_from, year_to, source, tag, author), 10_000, 0)
        papers = [h.paper for h in hits]
    return PlainTextResponse(
        bibtex.export(papers),
        media_type="application/x-bibtex",
        headers={"Content-Disposition": 'attachment; filename="orbital-library.bib"'},
    )


# ---------------------------------------------------------------- imports


@router.post(
    "/import/pdf",
    operation_id="importPdf",
    summary="Add a PDF from this computer (the request body is the PDF)",
    response_model=ImportResponse,
    status_code=201,
    openapi_extra={
        "requestBody": {
            "content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}},
            "required": True,
        }
    },
)
async def import_pdf(
    request: Request,
    response: Response,
    filename: Annotated[str, Query(min_length=1, max_length=255)],
) -> ImportResponse:
    if getattr(request.app.state, "storage_error", None):
        raise _problem(503, "storage_unavailable", "ORBITAL's local storage is unavailable.")
    # Not a type a page elsewhere can send without asking first (CORS preflight).
    media_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if media_type != "application/pdf":
        raise _problem(415, "not_pdf_content", "Send the PDF as the body, as application/pdf.")
    data_dir: Path = request.app.state.data_dir
    (data_dir / "tmp").mkdir(parents=True, exist_ok=True)
    size = 0
    with tempfile.NamedTemporaryFile(dir=data_dir / "tmp", suffix=".pdf", delete=False) as handle:
        temp = Path(handle.name)
        try:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_PDF_BYTES:
                    raise _problem(
                        413, "too_large", f"PDFs are limited to {MAX_PDF_BYTES // 2**20} MB."
                    )
                handle.write(chunk)
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
    try:
        # Checksum, copy and text extraction take seconds for long PDFs: off the event loop.
        result = await run_in_threadpool(_import_file, data_dir, temp, filename)
    except ValueError as error:
        raise _problem(422, "not_a_pdf", str(error)) from error
    finally:
        temp.unlink(missing_ok=True)
    return _imported(result, response)


def _import_file(data_dir: Path, path: Path, filename: str) -> ImportResult:
    conn = connect(database_path(data_dir))
    try:
        return import_local_pdf(Library(conn, data_dir), path, filename)
    finally:
        conn.close()


@router.get(
    "/arxiv/search",
    operation_id="searchArxiv",
    summary="Search arXiv (cached for a day per query, within arXiv's rules)",
    response_model=ArxivSearchResponse,
    responses=_PROBLEMS,
)
def arxiv_search(
    request: Request,
    conn: Database,
    q: Annotated[str, Query(min_length=1, max_length=300)],
    max_results: Annotated[int, Query(ge=1, le=50)] = 20,
) -> ArxivSearchResponse:
    library = _library(request, conn)
    with _downloader(request, conn) as downloader:
        try:
            entries, total = search_arxiv(downloader, q, max_results)
        except (Refused, DisallowedURL, FetchFailed, SourceError, ValueError) as error:
            raise _source_errors(error) from error
    results = []
    for e in entries:
        duplicate = library.find_duplicate(arxiv_id=e.arxiv_id, doi=e.doi)
        results.append(
            ArxivCandidate(
                arxiv_id=e.arxiv_id,
                title=e.title,
                authors=e.authors,
                year=e.year,
                abstract=e.abstract,
                primary_category=e.primary_category,
                abs_url=e.abs_url,
                in_library=duplicate[0] if duplicate else None,
                in_library_has_pdf=_has_pdf(library, duplicate[0] if duplicate else None),
            )
        )
    return ArxivSearchResponse(results=results, total=total)


@router.post(
    "/import/arxiv",
    operation_id="importArxiv",
    summary="Add a paper from arXiv, by id",
    response_model=ImportResponse,
    status_code=201,
    responses=_PROBLEMS,
)
def arxiv_import(
    body: ArxivImport, request: Request, response: Response, conn: Database
) -> ImportResponse:
    with _downloader(request, conn) as downloader:
        try:
            result = import_arxiv(_library(request, conn), downloader, body.arxiv_id, body.with_pdf)
        except (Refused, DisallowedURL, FetchFailed, SourceError, ValueError) as error:
            raise _source_errors(error) from error
    return _imported(result, response)


@router.get(
    "/ntrs/search",
    operation_id="searchNtrs",
    summary="Search NASA's Technical Reports Server",
    response_model=NtrsSearchResponse,
    responses=_PROBLEMS,
)
def ntrs_search(
    request: Request,
    conn: Database,
    q: Annotated[str, Query(min_length=1, max_length=300)],
    size: Annotated[int, Query(ge=1, le=50)] = 20,
) -> NtrsSearchResponse:
    library = _library(request, conn)
    with _downloader(request, conn) as downloader:
        try:
            records, total = search_ntrs(downloader, q, size)
        except (Refused, DisallowedURL, FetchFailed, SourceError, ValueError) as error:
            raise _source_errors(error) from error
    results = []
    for r in records:
        duplicate = library.find_duplicate(ntrs_id=r.ntrs_id, doi=r.doi)
        results.append(
            NtrsCandidate(
                ntrs_id=r.ntrs_id,
                title=r.title,
                authors=r.authors,
                year=r.year,
                abstract=r.abstract,
                venue=r.venue,
                report_number=r.report_number,
                citation_url=r.citation_url,
                has_pdf=r.pdf_url is not None,
                has_fulltext=r.fulltext_url is not None,
                copyright=r.copyright,
                in_library=duplicate[0] if duplicate else None,
                in_library_has_pdf=_has_pdf(library, duplicate[0] if duplicate else None),
            )
        )
    return NtrsSearchResponse(results=results, total=total)


@router.post(
    "/import/ntrs",
    operation_id="importNtrs",
    summary="Add a NASA technical report, by NTRS id",
    response_model=ImportResponse,
    status_code=201,
    responses=_PROBLEMS,
)
def ntrs_import(
    body: NtrsImport, request: Request, response: Response, conn: Database
) -> ImportResponse:
    with _downloader(request, conn) as downloader:
        try:
            result = import_ntrs(_library(request, conn), downloader, body.ntrs_id, body.with_pdf)
        except (Refused, DisallowedURL, FetchFailed, SourceError, ValueError) as error:
            raise _source_errors(error) from error
    return _imported(result, response)
