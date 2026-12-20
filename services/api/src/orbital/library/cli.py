"""``orbital library …``: the paper library from a terminal.

orbital library import PATH...          # PDFs, or folders of PDFs (recursive)
orbital library search [QUERY]          # full-text search; no query lists the newest
orbital library arxiv QUERY             # search arXiv; then: add-arxiv ID...
orbital library ntrs QUERY              # search NASA NTRS; then: add-ntrs ID...
orbital library export [--out FILE]     # BibTeX
orbital library stats
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from collections.abc import Callable, Iterable
from pathlib import Path

import httpx

from orbital.ingest import DisallowedURL, Downloader, FetchFailed, Refused
from orbital.library import bibtex
from orbital.library.importers import (
    ImportResult,
    import_arxiv,
    import_local_pdf,
    import_ntrs,
    search_arxiv,
    search_ntrs,
)
from orbital.library.sources import SourceError
from orbital.library.store import Filters, Library


def add_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    library = commands.add_parser("library", help="the paper library").add_subparsers(
        dest="action", required=True
    )
    imp = library.add_parser("import", help="add PDFs from this computer")
    imp.add_argument("paths", nargs="+", type=Path)
    search = library.add_parser("search", help="search the library's full text")
    search.add_argument("query", nargs="?", default="")
    search.add_argument("--limit", type=int, default=20)
    search.add_argument("--source", choices=["local", "arxiv", "ntrs"])
    search.add_argument("--tag")
    arxiv = library.add_parser("arxiv", help="search arXiv")
    arxiv.add_argument("query")
    arxiv.add_argument("--max", type=int, default=10)
    add_arxiv = library.add_parser("add-arxiv", help="add papers from arXiv by id")
    add_arxiv.add_argument("ids", nargs="+")
    add_arxiv.add_argument("--no-pdf", action="store_true", help="metadata and abstract only")
    ntrs = library.add_parser("ntrs", help="search NASA's Technical Reports Server")
    ntrs.add_argument("query")
    ntrs.add_argument("--size", type=int, default=10)
    add_ntrs = library.add_parser("add-ntrs", help="add NASA reports by NTRS id")
    add_ntrs.add_argument("ids", nargs="+")
    add_ntrs.add_argument("--no-pdf", action="store_true", help="metadata and full text only")
    export = library.add_parser("export", help="BibTeX for the library (or one tag)")
    export.add_argument("--out", type=Path)
    export.add_argument("--tag")
    library.add_parser("stats", help="counts by source and year")


def _pdfs(paths: Iterable[Path]) -> list[Path]:
    found: list[Path] = []
    for path in paths:
        if path.is_dir():
            found += sorted(p for p in path.rglob("*") if p.suffix.lower() == ".pdf")
        else:
            found.append(path)
    return found


def _report(label: str, result: ImportResult) -> None:
    mark = "+" if result.created else "="
    print(f"{mark} {label}: paper {result.paper_id}, {result.message}")


def _add_each(ids: list[str], add: Callable[[str], ImportResult]) -> int:
    code = 0
    for item in ids:
        try:
            _report(item, add(item))
        except Refused as error:
            print(f"refused: {error}; stopping", file=sys.stderr)
            return 3
        except (FetchFailed, SourceError, DisallowedURL, ValueError) as error:
            print(f"! {item}: {error}", file=sys.stderr)
            code = 4
    return code


def run(
    args: argparse.Namespace,
    conn: sqlite3.Connection,
    directory: Path,
    transport: httpx.BaseTransport | None,
) -> int:
    library = Library(conn, directory)
    action = args.action
    if action == "import":
        code = 0
        for pdf in _pdfs(args.paths):
            try:
                _report(pdf.name, import_local_pdf(library, pdf, pdf.name))
            except (OSError, ValueError) as error:
                print(f"! {pdf}: {error}", file=sys.stderr)
                code = 4
        return code
    if action == "search":
        hits, total = library.search(
            args.query, Filters(source=args.source, tag=args.tag), args.limit
        )
        print(f"{total} paper(s)")
        for hit in hits:
            p = hit.paper
            who = ", ".join(p.authors[:3]) + (" et al." if len(p.authors) > 3 else "")
            print(f"[{p.id}] {p.title} ({p.year or 'n.d.'}) {who} · {p.source}")
            context = "".join(f"[{s.text}]" if s.match else s.text for s in hit.snippet)
            if context:
                print(f"     {' '.join(context.split())[:160]}")
        return 0
    if action == "export":
        hits, _ = library.search("", Filters(tag=args.tag), 100_000)
        text = bibtex.export(h.paper for h in hits)
        if args.out:
            args.out.write_text(text, encoding="utf-8")
            print(f"{len(hits)} entries written to {args.out}")
        else:
            print(text, end="")
        return 0
    if action == "stats":
        stats = library.stats()
        print(
            f"{stats['total']} papers: "
            + ", ".join(f"{n} {s}" for s, n in stats["by_source"].items())
        )
        if stats["year_min"]:
            print(f"years {stats['year_min']} to {stats['year_max']}")
        return 0

    with Downloader(conn, directory, transport=transport) as downloader:
        try:
            if action == "arxiv":
                entries, total = search_arxiv(downloader, args.query, args.max)
                print(f"{total} result(s) on arXiv; showing {len(entries)}")
                for e in entries:
                    here = library.find_duplicate(arxiv_id=e.arxiv_id)
                    mark = f" (in library: {here[0]})" if here else ""
                    print(f"{e.arxiv_id}  {e.title} ({e.year}){mark}")
                return 0
            if action == "ntrs":
                records, total = search_ntrs(downloader, args.query, args.size)
                print(f"{total} result(s) on NTRS; showing {len(records)}")
                for r in records:
                    here = library.find_duplicate(ntrs_id=r.ntrs_id)
                    mark = f" (in library: {here[0]})" if here else ""
                    print(f"{r.ntrs_id}  {r.title} ({r.year}){mark}")
                return 0
        except Refused as error:
            print(f"refused: {error}", file=sys.stderr)
            return 3
        except (FetchFailed, SourceError, DisallowedURL, ValueError) as error:
            print(f"failed: {error}", file=sys.stderr)
            return 4
        if action == "add-arxiv":
            return _add_each(
                args.ids, lambda i: import_arxiv(library, downloader, i, not args.no_pdf)
            )
        return _add_each(args.ids, lambda i: import_ntrs(library, downloader, i, not args.no_pdf))
