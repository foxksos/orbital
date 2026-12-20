"""Adding papers: from a PDF on this computer, from arXiv, from NASA NTRS.

Every network request goes through the ``Downloader``, so each source's rules
apply, and every paper records the download its metadata came from
(``fetch_id``). A paper already in the library is found, not added again:
the importers check identifiers before downloading anything. A paper that
is here without its PDF gets the PDF when it is imported again with one (or
its PDF is uploaded).

Licensing: arXiv PDFs are kept for personal research use (arXiv's terms);
each NTRS paper stores its copyright determination; a PDF from this computer
keeps whatever license its metadata states, if any.
"""

from __future__ import annotations

import hashlib
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from orbital.ingest import Downloader, FetchFailed
from orbital.library.pdf import extract_pdf
from orbital.library.sources import (
    ArxivEntry,
    NtrsRecord,
    SourceError,
    arxiv_id,
    arxiv_ids_url,
    arxiv_search_url,
    ntrs_record_url,
    ntrs_search_url,
    parse_arxiv_feed,
    parse_ntrs_citation,
    parse_ntrs_search,
)
from orbital.library.store import DuplicatePaper, Library, PaperInput

MAX_PDF_BYTES: Final = 200 * 1024 * 1024
ARXIV_LICENSE: Final = (
    "arXiv e-print: copyright of its authors; the license is on its arXiv page. "
    "Kept for personal research use."
)


@dataclass(frozen=True)
class ImportResult:
    paper_id: int
    created: bool
    message: str


def _pages(n: int) -> str:
    return f"{n} page" if n == 1 else f"{n} pages"


def _existing(error: DuplicatePaper) -> ImportResult:
    return ImportResult(error.existing_id, False, str(error))


def _failure(error: FetchFailed) -> str:
    return f"HTTP {error.http_status}" if error.http_status else "network error"


def _without_pdf(library: Library, paper_id: int) -> bool:
    paper = library.get(paper_id)
    return paper is not None and paper.pdf_path is None


def _attach(
    library: Library, paper_id: int, pdf_path: str, sha256: str, pdf: Path, title: str
) -> ImportResult:
    """Give the paper already here (without a PDF) this PDF and its text."""
    info = extract_pdf(pdf, title)
    current = library.get(paper_id)
    use_text = info.status == "extracted" and (
        current is None or current.text_status != "extracted"
    )
    try:
        library.attach_pdf(
            paper_id,
            pdf_path=pdf_path,
            pdf_sha256=sha256,
            pages=info.pages,
            text_status=info.status,
            text_source="pdf" if use_text else None,
            body=info.text if use_text else None,
            license=info.license,
        )
    except DuplicatePaper as error:
        return _existing(error)
    return ImportResult(
        paper_id, False, f"already in the library: its PDF was added ({_pages(info.pages)})"
    )


# ---------------------------------------------------------------- this computer


def import_local_pdf(library: Library, source: Path, filename: str) -> ImportResult:
    """Copy a PDF into the library (stored by checksum) and index its text."""
    size = source.stat().st_size
    if size > MAX_PDF_BYTES:
        raise ValueError(f"PDFs are limited to {MAX_PDF_BYTES // (1024 * 1024)} MB")
    with source.open("rb") as handle:
        if handle.read(5) != b"%PDF-":
            raise ValueError(f"{filename} is not a PDF")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    duplicate = library.find_duplicate(pdf_sha256=digest)
    if duplicate:
        return _existing(DuplicatePaper(*duplicate))

    relative = f"papers/local/{digest}.pdf"
    target = library.data_dir / relative
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_suffix(".pdf.part")
        shutil.copyfile(source, partial)
        os.replace(partial, target)

    stem = Path(filename).stem.replace("_", " ").strip() or "Untitled"
    info = extract_pdf(target, stem)
    doi, arxiv = info.doi, info.arxiv_id
    set_aside: list[str] = []
    while (match := library.find_duplicate(doi=doi, arxiv_id=arxiv)) is not None:
        existing_id, field_name = match
        if _without_pdf(library, existing_id):
            return _attach(library, existing_id, relative, digest, target, stem)
        from_text = info.doi_from_text if field_name == "doi" else info.arxiv_id_from_text
        if not from_text:  # the PDF's own metadata names a paper already here
            target.unlink(missing_ok=True)
            return _existing(DuplicatePaper(existing_id, field_name))
        # An id read from the page is not reason enough to refuse the file.
        set_aside.append(f"its {field_name} is paper {existing_id}'s, so it was left out")
        doi, arxiv = (None, arxiv) if field_name == "doi" else (doi, None)
    try:
        paper_id = library.add(
            PaperInput(
                title=info.title or stem,
                source="local",
                authors=info.authors,
                year=info.year,
                doi=doi,
                arxiv_id=arxiv,
                source_url=f"https://arxiv.org/abs/{arxiv}" if arxiv else None,
                pdf_path=relative,
                pdf_sha256=digest,
                pages=info.pages,
                text_status=info.status,
                text_source="pdf" if info.status == "extracted" else None,
                license=info.license,
            ),
            info.text,
        )
    except DuplicatePaper as error:
        target.unlink(missing_ok=True)  # same paper, another file: keep the first
        return _existing(error)
    note = {
        "extracted": f"text extracted from {_pages(info.pages)}",
        "no_text_layer": "no text layer (a scan?): searchable by its metadata only",
        "failed": "the PDF could not be read: searchable by its file name only",
    }[info.status]
    return ImportResult(paper_id, True, "; ".join([f"added: {note}", *set_aside]))


# ---------------------------------------------------------------- arXiv


def search_arxiv(
    downloader: Downloader, query: str, max_results: int = 20
) -> tuple[list[ArxivEntry], int]:
    result = downloader.fetch("arxiv", arxiv_search_url(query, max_results))
    return parse_arxiv_feed(result.read_bytes())


def import_arxiv(
    library: Library, downloader: Downloader, raw_id: str, with_pdf: bool = True
) -> ImportResult:
    paper_id = arxiv_id(raw_id)
    if paper_id is None:
        raise ValueError(f"not an arXiv id: {raw_id!r}")
    duplicate = library.find_duplicate(arxiv_id=paper_id)
    if duplicate and with_pdf and _without_pdf(library, duplicate[0]):
        pdf = downloader.fetch("arxiv", f"https://arxiv.org/pdf/{paper_id}")
        relative = pdf.path.relative_to(library.data_dir).as_posix()
        return _attach(library, duplicate[0], relative, pdf.sha256, pdf.path, paper_id)
    if duplicate:
        return _existing(DuplicatePaper(*duplicate))

    meta = downloader.fetch("arxiv", arxiv_ids_url([paper_id]))
    entries, _ = parse_arxiv_feed(meta.read_bytes())
    entry = next((e for e in entries if e.arxiv_id == paper_id), None)
    if entry is None:
        raise SourceError(f"arXiv has no paper {paper_id}")

    body, pages, status, source_kind, license_text = entry.abstract, None, "no_text", None, None
    pdf_path = pdf_sha256 = None
    if with_pdf:
        pdf = downloader.fetch("arxiv", entry.pdf_url)
        info = extract_pdf(pdf.path, entry.title)
        pdf_path = pdf.path.relative_to(library.data_dir).as_posix()
        pdf_sha256, pages, status = pdf.sha256, info.pages, info.status
        if info.status == "extracted":
            body, source_kind = info.text, "pdf"
        license_text = info.license
    try:
        new_id = library.add(
            PaperInput(
                title=entry.title,
                source="arxiv",
                authors=entry.authors,
                abstract=entry.abstract,
                year=entry.year,
                published=entry.published,
                venue=entry.journal_ref,
                doi=entry.doi,
                arxiv_id=entry.arxiv_id,
                source_url=entry.abs_url,
                pdf_path=pdf_path,
                pdf_sha256=pdf_sha256,
                pages=pages,
                text_status=status,
                text_source=source_kind,
                license=license_text or ARXIV_LICENSE,
                fetch_id=meta.fetch_id,
            ),
            body,
        )
    except DuplicatePaper as error:
        return _existing(error)
    what = f"with its PDF ({_pages(pages or 0)})" if pdf_path else "metadata only"
    return ImportResult(new_id, True, f"added from arXiv, {what}")


# ---------------------------------------------------------------- NASA NTRS


def search_ntrs(downloader: Downloader, query: str, size: int = 20) -> tuple[list[NtrsRecord], int]:
    result = downloader.fetch("ntrs", ntrs_search_url(query, size))
    return parse_ntrs_search(result.read_bytes())


def import_ntrs(
    library: Library, downloader: Downloader, ntrs_id: str, with_pdf: bool = True
) -> ImportResult:
    ntrs_id = ntrs_id.strip()
    duplicate = library.find_duplicate(ntrs_id=ntrs_id)
    if duplicate and not (with_pdf and _without_pdf(library, duplicate[0])):
        return _existing(DuplicatePaper(*duplicate))

    meta = downloader.fetch("ntrs", ntrs_record_url(ntrs_id))
    record = parse_ntrs_citation(meta.read_bytes())
    missing: list[str] = []

    if duplicate:  # here without its PDF: add the PDF, if NTRS has one
        if record.pdf_url is None:
            return ImportResult(duplicate[0], False, "already in the library; NTRS has no PDF")
        try:
            pdf = downloader.fetch("ntrs", record.pdf_url)
        except FetchFailed as error:
            message = f"already in the library; its PDF could not be downloaded ({_failure(error)})"
            return ImportResult(duplicate[0], False, message)
        relative = pdf.path.relative_to(library.data_dir).as_posix()
        return _attach(library, duplicate[0], relative, pdf.sha256, pdf.path, record.title)

    body, status, source_kind = record.abstract, "no_text", None
    if record.fulltext_url:
        # NTRS publishes the full text, OCR'd for scanned reports.
        try:
            raw = downloader.fetch("ntrs", record.fulltext_url).read_bytes()
        except FetchFailed as error:
            missing.append(f"the full text ({_failure(error)})")
        else:
            decoded = raw.decode("utf-8", errors="replace").strip()
            if decoded:
                body, status, source_kind = decoded, "extracted", "ntrs_fulltext"
    pdf_path = pdf_sha256 = None
    pages = None
    if with_pdf and record.pdf_url:
        try:
            pdf = downloader.fetch("ntrs", record.pdf_url)
        except FetchFailed as error:
            missing.append(f"the PDF ({_failure(error)})")
        else:
            pdf_path = pdf.path.relative_to(library.data_dir).as_posix()
            pdf_sha256 = pdf.sha256
            info = extract_pdf(pdf.path, record.title)
            pages = info.pages
            if status != "extracted":
                status = info.status
                if info.status == "extracted":
                    body, source_kind = info.text, "pdf"
    try:
        new_id = library.add(
            PaperInput(
                title=record.title,
                source="ntrs",
                authors=record.authors,
                abstract=record.abstract,
                year=record.year,
                published=record.published,
                venue=record.venue,
                doi=record.doi,
                ntrs_id=record.ntrs_id,
                report_number=record.report_number,
                source_url=record.citation_url,
                pdf_path=pdf_path,
                pdf_sha256=pdf_sha256,
                pages=pages,
                text_status=status,
                text_source=source_kind,
                copyright=record.copyright,
                license="Cite NASA STI Compliance and Distribution Services as the source.",
                fetch_id=meta.fetch_id,
                doc_type=record.sti_type,
            ),
            body,
        )
    except DuplicatePaper as error:
        return _existing(error)
    what = "with its PDF" if pdf_path else "without a PDF"
    full = " and full text" if source_kind == "ntrs_fulltext" else ""
    gaps = f"; {' and '.join(missing)} could not be downloaded" if missing else ""
    return ImportResult(new_id, True, f"added from NASA NTRS{full}, {what}{gaps}")
