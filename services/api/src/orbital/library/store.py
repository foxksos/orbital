"""The paper library: papers, authors, tags, notes and full-text search.

Search uses SQLite FTS5 with BM25 ranking over five columns, weighted title
10, authors 5, abstract 3, notes 2 and full text 1, with Porter stemming
(``transfers`` finds ``transfer``). User input never reaches FTS5 syntax
directly: ``fts_query`` turns it into quoted terms and phrases.
"""

from __future__ import annotations

import re
import sqlite3
import time
import unicodedata
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

Source = str  # local, arxiv or ntrs

_WEIGHTS: Final = "10.0, 5.0, 3.0, 1.0, 2.0"  # title, authors, abstract, body, notes
_MARK_START: Final = "\x02"
_MARK_END: Final = "\x03"
MAX_NOTES_CHARS: Final = 20_000
MAX_TAG_CHARS: Final = 40
#: Words offered for a partly typed last word (search as you type).
MAX_COMPLETIONS: Final = 20


@dataclass
class PaperInput:
    title: str
    source: Source
    authors: list[str] = field(default_factory=list)
    abstract: str | None = None
    year: int | None = None
    published: str | None = None
    venue: str | None = None
    doi: str | None = None
    arxiv_id: str | None = None
    ntrs_id: str | None = None
    report_number: str | None = None
    source_url: str | None = None
    pdf_path: str | None = None
    pdf_sha256: str | None = None
    pages: int | None = None
    text_status: str = "no_text"
    text_source: str | None = None
    license: str | None = None
    copyright: str | None = None
    fetch_id: int | None = None
    doc_type: str | None = None


@dataclass
class Paper:
    id: int
    title: str
    source: Source
    authors: list[str]
    tags: list[str]
    abstract: str | None
    year: int | None
    published: str | None
    venue: str | None
    doi: str | None
    arxiv_id: str | None
    ntrs_id: str | None
    report_number: str | None
    source_url: str | None
    pdf_path: str | None
    pdf_sha256: str | None
    pages: int | None
    text_status: str
    text_source: str | None
    license: str | None
    copyright: str | None
    notes: str
    added_at: float
    updated_at: float
    fetch_id: int | None
    doc_type: str | None = None


@dataclass
class Segment:
    text: str
    match: bool


@dataclass
class Hit:
    paper: Paper
    snippet: list[Segment]
    score: float | None


@dataclass
class Filters:
    year_from: int | None = None
    year_to: int | None = None
    source: Source | None = None
    tag: str | None = None
    author: str | None = None


class DuplicatePaper(Exception):  # noqa: N818 - raised as "DuplicatePaper(existing_id)"
    def __init__(self, existing_id: int, field_name: str) -> None:
        super().__init__(f"already in the library (same {field_name}): paper {existing_id}")
        self.existing_id = existing_id
        self.field_name = field_name


def fts_query(text: str, complete: Callable[[str], list[str]] | None = None) -> str | None:
    """User text → a safe FTS5 query: quoted terms and phrases, all required.

    ``"hohmann transfer" geostat`` → ``"hohmann transfer" "geostat"*``: the last
    bare word (3+ characters) also matches as a prefix, for search-as-you-type.
    A hyphenated word is a phrase (``bi-elliptic`` → ``"bi elliptic"``).

    The index holds Porter stems, so a partial word longer than its stem
    ("optimi", stem "optim") is no prefix of anything: ``complete`` names the
    library's words that start with it, and they are matched as well.
    """
    parts: list[str] = []
    last_bare: int | None = None
    for phrase, word in re.findall(r'"([^"]*)"?|(\S+)', text):
        words = re.findall(r"\w+", phrase or word)
        if not words:
            continue
        parts.append('"' + " ".join(words) + '"')
        last_bare = len(parts) - 1 if word and len(words) == 1 and len(words[0]) >= 3 else None
    if not parts:
        return None
    if last_bare is not None and last_bare == len(parts) - 1:
        word = parts[-1][1:-1]
        words = complete(word) if complete else []
        options = [parts[-1] + "*", *('"' + w.replace('"', '""') + '"' for w in words if w != word)]
        if len(options) > 1:
            # FTS5 takes no implicit AND before a parenthesis: spell the ANDs out.
            return " AND ".join([*parts[:-1], "(" + " OR ".join(options) + ")"])
        parts[-1] = options[0]
    return " ".join(parts)


def _fold(text: str) -> str:
    """Lowercase, without diacritics: how the word list stores words."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def normalize_tag(tag: str) -> str:
    return " ".join(tag.lower().split())[:MAX_TAG_CHARS]


def _segments(snippet: str) -> list[Segment]:
    segments: list[Segment] = []
    for piece in re.split(f"({_MARK_START}[^{_MARK_END}]*{_MARK_END})", snippet):
        if not piece:
            continue
        if piece.startswith(_MARK_START):
            segments.append(Segment(piece.strip(_MARK_START + _MARK_END), True))
        else:
            segments.append(Segment(piece, False))
    return segments


class Library:
    def __init__(self, conn: sqlite3.Connection, data_dir: Path) -> None:
        self.conn = conn
        self.data_dir = data_dir

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        self.conn.execute("COMMIT")

    # ------------------------------------------------------------ adding

    def find_duplicate(
        self,
        *,
        doi: str | None = None,
        arxiv_id: str | None = None,
        ntrs_id: str | None = None,
        pdf_sha256: str | None = None,
    ) -> tuple[int, str] | None:
        for column, value in (
            ("doi", doi),
            ("arxiv_id", arxiv_id),
            ("ntrs_id", ntrs_id),
            ("pdf_sha256", pdf_sha256),
        ):
            if value:
                row = self.conn.execute(
                    f"SELECT id FROM papers WHERE {column} = ?",
                    (value,),
                ).fetchone()
                if row:
                    return int(row[0]), column.replace("_", " ").replace("pdf sha256", "PDF")
        return None

    def add(self, paper: PaperInput, body: str = "") -> int:
        """Insert a paper and index it; raises ``DuplicatePaper`` if it is already here."""
        duplicate = self.find_duplicate(
            doi=paper.doi,
            arxiv_id=paper.arxiv_id,
            ntrs_id=paper.ntrs_id,
            pdf_sha256=paper.pdf_sha256,
        )
        if duplicate:
            raise DuplicatePaper(*duplicate)
        now = time.time()
        with self._transaction():
            cursor = self.conn.execute(
                "INSERT INTO papers (title, abstract, year, published, venue, doi, arxiv_id, "
                "ntrs_id, report_number, source, source_url, pdf_path, pdf_sha256, pages, "
                "text_status, text_source, license, copyright, added_at, updated_at, fetch_id, "
                f"doc_type) VALUES ({', '.join('?' * 22)})",
                (
                    " ".join(paper.title.split()) or "Untitled",
                    paper.abstract,
                    paper.year,
                    paper.published,
                    paper.venue,
                    paper.doi,
                    paper.arxiv_id,
                    paper.ntrs_id,
                    paper.report_number,
                    paper.source,
                    paper.source_url,
                    paper.pdf_path,
                    paper.pdf_sha256,
                    paper.pages,
                    paper.text_status,
                    paper.text_source,
                    paper.license,
                    paper.copyright,
                    now,
                    now,
                    paper.fetch_id,
                    paper.doc_type,
                ),
            )
            paper_id = int(cursor.lastrowid or 0)
            self._set_authors(paper_id, paper.authors)
            self.conn.execute(
                "INSERT INTO papers_fts (rowid, title, authors, abstract, body, notes) "
                "VALUES (?, ?, ?, ?, ?, '')",
                (paper_id, paper.title, "; ".join(paper.authors), paper.abstract or "", body),
            )
            self._remember_words(paper.title, "; ".join(paper.authors), paper.abstract, body)
        return paper_id

    def attach_pdf(
        self,
        paper_id: int,
        *,
        pdf_path: str,
        pdf_sha256: str,
        pages: int | None,
        text_status: str,
        text_source: str | None,
        body: str | None,
        license: str | None = None,
    ) -> None:
        """Give a paper that has no PDF its PDF. Its text, if it has one,
        becomes the paper's indexed full text."""
        duplicate = self.find_duplicate(pdf_sha256=pdf_sha256)
        if duplicate and duplicate[0] != paper_id:
            raise DuplicatePaper(*duplicate)
        changes: dict[str, Any] = {
            "pdf_path": pdf_path,
            "pdf_sha256": pdf_sha256,
            "pages": pages,
            "updated_at": time.time(),
        }
        if body:
            changes.update(text_status=text_status, text_source=text_source)
        if license:
            changes["license"] = license
        assignments = ", ".join(f"{column} = ?" for column in changes)
        with self._transaction():
            self.conn.execute(
                f"UPDATE papers SET {assignments} WHERE id = ?", (*changes.values(), paper_id)
            )
            if body:
                self.conn.execute(
                    "UPDATE papers_fts SET body = ? WHERE rowid = ?", (body, paper_id)
                )
                self._remember_words(body)

    def _remember_words(self, *texts: str | None) -> None:
        words = " ".join(t for t in texts if t)
        if words.strip():
            self.conn.execute("INSERT INTO search_words (words) VALUES (?)", (words,))

    def _completions(self, prefix: str) -> list[str]:
        folded = _fold(prefix)
        rows = self.conn.execute(
            "SELECT term FROM search_words_vocab WHERE term >= ? AND term < ? "
            "ORDER BY doc DESC, term LIMIT ?",
            (folded, folded + "\U0010ffff", MAX_COMPLETIONS),
        ).fetchall()
        return [str(row[0]) for row in rows]

    def _set_authors(self, paper_id: int, authors: Sequence[str]) -> None:
        self.conn.execute("DELETE FROM paper_authors WHERE paper_id = ?", (paper_id,))
        self.conn.executemany(
            "INSERT INTO paper_authors (paper_id, position, name) VALUES (?, ?, ?)",
            [(paper_id, n, " ".join(a.split())) for n, a in enumerate(authors) if a.strip()],
        )

    # ------------------------------------------------------------ reading

    def _papers(self, rows: Sequence[sqlite3.Row]) -> list[Paper]:
        if not rows:
            return []
        ids = [row["id"] for row in rows]
        marks = ", ".join("?" for _ in ids)
        authors: dict[int, list[str]] = {i: [] for i in ids}
        for a in self.conn.execute(
            f"SELECT paper_id, name FROM paper_authors WHERE paper_id IN ({marks}) "
            "ORDER BY paper_id, position",
            ids,
        ):
            authors[a["paper_id"]].append(a["name"])
        tags: dict[int, list[str]] = {i: [] for i in ids}
        for t in self.conn.execute(
            f"SELECT paper_id, tag FROM paper_tags WHERE paper_id IN ({marks}) ORDER BY tag",
            ids,
        ):
            tags[t["paper_id"]].append(t["tag"])
        columns = Paper.__dataclass_fields__.keys() - {"authors", "tags"}
        return [
            Paper(authors=authors[row["id"]], tags=tags[row["id"]], **{c: row[c] for c in columns})
            for row in rows
        ]

    def get(self, paper_id: int) -> Paper | None:
        row = self.conn.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
        papers = self._papers([row]) if row else []
        return papers[0] if papers else None

    def all(self) -> list[Paper]:
        return self._papers(self.conn.execute("SELECT * FROM papers ORDER BY id").fetchall())

    def search(
        self, text: str = "", filters: Filters | None = None, limit: int = 25, offset: int = 0
    ) -> tuple[list[Hit], int]:
        filters = filters or Filters()
        where: list[str] = []
        params: list[Any] = []
        if filters.year_from is not None:
            where.append("p.year >= ?")
            params.append(filters.year_from)
        if filters.year_to is not None:
            where.append("p.year <= ?")
            params.append(filters.year_to)
        if filters.source:
            where.append("p.source = ?")
            params.append(filters.source)
        if filters.tag:
            where.append(
                "EXISTS (SELECT 1 FROM paper_tags t WHERE t.paper_id = p.id AND t.tag = ?)"
            )
            params.append(normalize_tag(filters.tag))
        if filters.author:
            pattern = filters.author.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            where.append(
                "EXISTS (SELECT 1 FROM paper_authors a WHERE a.paper_id = p.id "
                "AND a.name LIKE ? ESCAPE '\\')"
            )
            params.append(f"%{pattern}%")

        query = fts_query(text, self._completions)
        if query is None:
            clause = f"WHERE {' AND '.join(where)}" if where else ""
            total = self.conn.execute(f"SELECT count(*) FROM papers p {clause}", params).fetchone()[
                0
            ]
            rows = self.conn.execute(
                f"SELECT p.* FROM papers p {clause} "
                "ORDER BY p.added_at DESC, p.id DESC LIMIT ? OFFSET ?",
                (*params, limit, offset),
            ).fetchall()
            papers = self._papers(rows)
            return [
                Hit(p, [Segment((p.abstract or "")[:240], False)] if p.abstract else [], None)
                for p in papers
            ], total

        clause = " AND ".join(["papers_fts MATCH ?", *where])
        full = [query, *params]
        total = self.conn.execute(
            f"SELECT count(*) FROM papers_fts JOIN papers p ON p.id = papers_fts.rowid "
            f"WHERE {clause}",
            full,
        ).fetchone()[0]
        rows = self.conn.execute(
            f"SELECT p.*, bm25(papers_fts, {_WEIGHTS}) AS score, "
            f"snippet(papers_fts, -1, '{_MARK_START}', '{_MARK_END}', '…', 18) AS snip "
            "FROM papers_fts JOIN papers p ON p.id = papers_fts.rowid "
            f"WHERE {clause} ORDER BY score LIMIT ? OFFSET ?",
            (*full, limit, offset),
        ).fetchall()
        by_id = {p.id: p for p in self._papers(rows)}
        return [
            Hit(by_id[row["id"]], _segments(row["snip"] or ""), float(row["score"])) for row in rows
        ], total

    def tags(self) -> list[tuple[str, int]]:
        rows = self.conn.execute(
            "SELECT tag, count(*) AS n FROM paper_tags GROUP BY tag ORDER BY n DESC, tag"
        ).fetchall()
        return [(r["tag"], int(r["n"])) for r in rows]

    def stats(self) -> dict[str, Any]:
        by_source = {
            r["source"]: int(r["n"])
            for r in self.conn.execute("SELECT source, count(*) AS n FROM papers GROUP BY source")
        }
        years = self.conn.execute("SELECT min(year), max(year) FROM papers").fetchone()
        return {
            "total": sum(by_source.values()),
            "by_source": by_source,
            "year_min": years[0],
            "year_max": years[1],
        }

    # ------------------------------------------------------------ changing

    def update(
        self,
        paper_id: int,
        *,
        title: str | None = None,
        authors: list[str] | None = None,
        year: int | None = None,
        clear_year: bool = False,
        doi: str | None = None,
        venue: str | None = None,
        notes: str | None = None,
        tags: list[str] | None = None,
    ) -> Paper | None:
        current = self.get(paper_id)
        if current is None:
            return None
        changes: dict[str, Any] = {}
        if title is not None and title.strip():
            changes["title"] = " ".join(title.split())
        if year is not None or clear_year:
            changes["year"] = year
        if doi is not None:
            changes["doi"] = doi or None
        if venue is not None:
            changes["venue"] = venue or None
        if notes is not None:
            changes["notes"] = notes[:MAX_NOTES_CHARS]
        with self._transaction():
            if changes:
                assignments = ", ".join(f"{column} = ?" for column in changes)
                self.conn.execute(
                    f"UPDATE papers SET {assignments}, updated_at = ? WHERE id = ?",
                    (*changes.values(), time.time(), paper_id),
                )
            if authors is not None:
                self._set_authors(paper_id, authors)
            if tags is not None:
                self.conn.execute("DELETE FROM paper_tags WHERE paper_id = ?", (paper_id,))
                cleaned = sorted({normalize_tag(t) for t in tags if t.strip()})
                self.conn.executemany(
                    "INSERT INTO paper_tags (paper_id, tag) VALUES (?, ?)",
                    [(paper_id, t) for t in cleaned],
                )
            updated = self.get(paper_id)
            assert updated is not None
            self.conn.execute(
                "UPDATE papers_fts SET title = ?, authors = ?, notes = ? WHERE rowid = ?",
                (updated.title, "; ".join(updated.authors), updated.notes, paper_id),
            )
            if changes or authors is not None:
                self._remember_words(updated.title, "; ".join(updated.authors), updated.notes)
        return self.get(paper_id)

    def delete(self, paper_id: int) -> bool:
        """Remove a paper. A PDF uploaded from this computer is deleted with it;
        a downloaded PDF stays with its download record."""
        paper = self.get(paper_id)
        if paper is None:
            return False
        with self._transaction():
            self.conn.execute("DELETE FROM papers_fts WHERE rowid = ?", (paper_id,))
            self.conn.execute("DELETE FROM papers WHERE id = ?", (paper_id,))
        if paper.pdf_path and paper.pdf_path.startswith("papers/"):
            (self.data_dir / paper.pdf_path).unlink(missing_ok=True)
        return True
