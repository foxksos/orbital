"""The SQLite database and its migrations.

Everything ORBITAL stores lives under one **data directory**: ``orbital.db``
(this module) and the downloaded files (``raw/``, see ``orbital.ingest``).
Its location is ``ORBITAL_DATA_DIR``, or ``./data`` relative to the working
directory (``services/api/data`` when run with ``pnpm dev:api``; gitignored).

Migrations are SQL scripts applied in order. ``PRAGMA user_version`` records
how many have run, and each one runs in its own transaction, so a failed
migration leaves the database at the previous version. Migrations are only
ever appended: an applied migration is never edited.
"""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Final

DATA_DIR_ENV: Final = "ORBITAL_DATA_DIR"
DATABASE_FILE: Final = "orbital.db"

#: Migration n (1-based) is MIGRATIONS[n - 1]. Append only.
MIGRATIONS: Final[tuple[str, ...]] = (
    # 1: the download log. Every request ORBITAL makes to a public source, and
    # every time it serves a cached copy instead, is one row: where the data
    # came from, when, under what license, and the checksum of what was kept.
    """
    CREATE TABLE fetches (
        id INTEGER PRIMARY KEY,
        source TEXT NOT NULL,
        url TEXT NOT NULL,
        requested_at REAL NOT NULL,  -- Unix time, seconds (UTC)
        outcome TEXT NOT NULL CHECK (outcome IN (
            'downloaded', 'not_modified', 'cached', 'refused', 'http_error', 'network_error'
        )),
        http_status INTEGER,
        bytes INTEGER,
        sha256 TEXT,
        content_type TEXT,
        path TEXT,  -- relative to the data directory
        etag TEXT,
        last_modified TEXT,
        license TEXT NOT NULL,
        detail TEXT
    );
    CREATE INDEX fetches_by_source ON fetches (source, requested_at);
    CREATE INDEX fetches_by_url ON fetches (url, requested_at);
    """,
    # 2: the paper library. One row per paper; identifiers are unique where
    # present, so a paper imported twice (by DOI, arXiv id, NTRS id or PDF
    # checksum) is found instead of duplicated. The full text lives only in
    # the FTS5 index, whose rowid is the paper's id.
    """
    CREATE TABLE papers (
        id INTEGER PRIMARY KEY,
        title TEXT NOT NULL,
        abstract TEXT,
        year INTEGER,
        published TEXT,  -- ISO 8601 date, when the source gives one
        venue TEXT,  -- journal or series
        doi TEXT,  -- lowercase, without https://doi.org/
        arxiv_id TEXT,  -- without version
        ntrs_id TEXT,
        report_number TEXT,
        source TEXT NOT NULL CHECK (source IN ('local', 'arxiv', 'ntrs')),
        source_url TEXT,  -- the paper's page at its source
        pdf_path TEXT,  -- relative to the data directory
        pdf_sha256 TEXT,
        pages INTEGER,
        text_status TEXT NOT NULL CHECK (text_status IN (
            'extracted', 'no_text_layer', 'no_text', 'failed'
        )),
        text_source TEXT,  -- pdf or ntrs_fulltext
        license TEXT,
        copyright TEXT,
        notes TEXT NOT NULL DEFAULT '',
        added_at REAL NOT NULL,
        updated_at REAL NOT NULL,
        fetch_id INTEGER REFERENCES fetches (id)  -- the download the metadata came from
    );
    CREATE UNIQUE INDEX papers_doi ON papers (doi) WHERE doi IS NOT NULL;
    CREATE UNIQUE INDEX papers_arxiv ON papers (arxiv_id) WHERE arxiv_id IS NOT NULL;
    CREATE UNIQUE INDEX papers_ntrs ON papers (ntrs_id) WHERE ntrs_id IS NOT NULL;
    CREATE UNIQUE INDEX papers_pdf ON papers (pdf_sha256) WHERE pdf_sha256 IS NOT NULL;
    CREATE INDEX papers_year ON papers (year);

    CREATE TABLE paper_authors (
        paper_id INTEGER NOT NULL REFERENCES papers (id) ON DELETE CASCADE,
        position INTEGER NOT NULL,
        name TEXT NOT NULL,
        PRIMARY KEY (paper_id, position)
    );
    CREATE TABLE paper_tags (
        paper_id INTEGER NOT NULL REFERENCES papers (id) ON DELETE CASCADE,
        tag TEXT NOT NULL,
        PRIMARY KEY (paper_id, tag)
    );
    CREATE INDEX paper_tags_by_tag ON paper_tags (tag);

    CREATE VIRTUAL TABLE papers_fts USING fts5(
        title, authors, abstract, body, notes,
        tokenize = 'porter unicode61 remove_diacritics 2'
    );
    """,
    # 3: the source's document type (NTRS: "Journal Article", "Conference
    # Paper", ...), for citations; and the words of the library as written,
    # not stemmed, to complete a word still being typed (the search index
    # holds Porter stems, and "optimi" is not a prefix of "optim"). The word
    # list is insert-only: words of a removed paper linger, which can only add
    # completions that match nothing.
    """
    ALTER TABLE papers ADD COLUMN doc_type TEXT;
    CREATE VIRTUAL TABLE search_words USING fts5(
        words, content = '', tokenize = 'unicode61 remove_diacritics 2'
    );
    CREATE VIRTUAL TABLE search_words_vocab USING fts5vocab(search_words, 'row');
    INSERT INTO search_words (words)
        SELECT coalesce(title, '') || ' ' || coalesce(authors, '') || ' '
            || coalesce(abstract, '') || ' ' || coalesce(body, '') || ' ' || coalesce(notes, '')
        FROM papers_fts;
    """,
    # 4: the satellite catalog. A snapshot is one CelesTrak GP download of a
    # group (OMM CSV), kept once per content checksum; every element set in
    # it traces to that download (fetch_id). Derived heights, period and
    # regime are stored with the elements (orbital.catalog.gp). Tracked
    # groups are refreshed on schedule, within CelesTrak's 2-hour cycle.
    """
    CREATE TABLE gp_snapshots (
        id INTEGER PRIMARY KEY,
        group_name TEXT NOT NULL,
        fetch_id INTEGER NOT NULL REFERENCES fetches (id),  -- the download it came from
        url TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        downloaded_at REAL NOT NULL,  -- when CelesTrak served this content
        objects INTEGER NOT NULL,
        epoch_min REAL,
        epoch_max REAL,
        UNIQUE (group_name, sha256)
    );
    CREATE INDEX gp_snapshots_by_group ON gp_snapshots (group_name, downloaded_at);

    CREATE TABLE gp_elements (
        snapshot_id INTEGER NOT NULL REFERENCES gp_snapshots (id) ON DELETE CASCADE,
        norad_id INTEGER NOT NULL,
        object_name TEXT NOT NULL,
        object_id TEXT,  -- international designator (COSPAR)
        epoch TEXT NOT NULL,  -- ISO 8601, UTC
        epoch_unix REAL NOT NULL,
        mean_motion REAL NOT NULL,  -- rev/day
        eccentricity REAL NOT NULL,
        inclination_deg REAL NOT NULL,
        raan_deg REAL NOT NULL,
        arg_pericenter_deg REAL NOT NULL,
        mean_anomaly_deg REAL NOT NULL,
        bstar REAL,
        mean_motion_dot REAL,
        mean_motion_ddot REAL,
        ephemeris_type INTEGER,
        classification TEXT,
        element_set_no INTEGER,
        rev_at_epoch INTEGER,
        semimajor_axis_km REAL,  -- SGP4's Brouwer mean semi-major axis (WGS-72)
        perigee_km REAL,  -- mean heights above the WGS-72 equatorial radius
        apogee_km REAL,
        period_min REAL,  -- 1440 / mean motion
        regime TEXT,  -- LEO, MEO, GEO, HEO or Other; NULL if SGP4 rejects the set
        PRIMARY KEY (snapshot_id, norad_id)
    ) WITHOUT ROWID;
    CREATE INDEX gp_elements_by_regime ON gp_elements (snapshot_id, regime);

    CREATE TABLE tracked_groups (
        group_name TEXT PRIMARY KEY,
        since REAL NOT NULL
    );
    """,
    # 5: finding a satellite's element sets by catalog number, across snapshots
    # (orbital analysis, R3).
    """
    CREATE INDEX gp_elements_by_norad ON gp_elements (norad_id);
    """,
)


def data_dir(environ: Mapping[str, str] | None = None) -> Path:
    environ = os.environ if environ is None else environ
    configured = environ.get(DATA_DIR_ENV, "").strip()
    return Path(configured or "data").expanduser().resolve()


def database_path(directory: Path) -> Path:
    return directory / DATABASE_FILE


def connect(path: Path) -> sqlite3.Connection:
    """A connection in autocommit mode; callers open transactions explicitly."""
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10.0, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")
    return conn


def schema_version(conn: sqlite3.Connection) -> int:
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


def migrate(conn: sqlite3.Connection, migrations: Sequence[str] = MIGRATIONS) -> int:
    """Apply the pending migrations; return the resulting schema version."""
    current = schema_version(conn)
    if current > len(migrations):
        raise RuntimeError(
            f"the database is at schema version {current}, newer than this ORBITAL "
            f"({len(migrations)}); upgrade ORBITAL or use another data directory"
        )
    for version in range(current + 1, len(migrations) + 1):
        script = migrations[version - 1]
        try:
            conn.executescript(
                f"BEGIN IMMEDIATE;\n{script}\nPRAGMA user_version = {version};\nCOMMIT;"
            )
        except sqlite3.Error:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    return schema_version(conn)


def open_database(directory: Path) -> sqlite3.Connection:
    """Connect to the data directory's database, migrated to the current schema."""
    conn = connect(database_path(directory))
    migrate(conn)
    return conn
