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
