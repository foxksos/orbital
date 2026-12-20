"""The SQLite database: location, connection settings and migrations."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from orbital.storage import (
    MIGRATIONS,
    connect,
    data_dir,
    database_path,
    migrate,
    open_database,
    schema_version,
)


def test_data_dir_comes_from_the_environment(tmp_path: Path) -> None:
    assert data_dir({"ORBITAL_DATA_DIR": str(tmp_path)}) == tmp_path.resolve()
    assert data_dir({}) == (Path.cwd() / "data").resolve()
    assert data_dir({"ORBITAL_DATA_DIR": "  "}) == (Path.cwd() / "data").resolve()


def test_open_database_creates_and_migrates(tmp_path: Path) -> None:
    conn = open_database(tmp_path / "nested")
    assert database_path(tmp_path / "nested").exists()
    assert schema_version(conn) == len(MIGRATIONS)
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "fetches" in tables


def test_connection_settings(tmp_path: Path) -> None:
    conn = connect(database_path(tmp_path))
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert conn.isolation_level is None


def test_migrate_is_idempotent(tmp_path: Path) -> None:
    conn = connect(database_path(tmp_path))
    assert migrate(conn) == len(MIGRATIONS)
    assert migrate(conn) == len(MIGRATIONS)


def test_a_failed_migration_leaves_the_previous_version(tmp_path: Path) -> None:
    conn = connect(database_path(tmp_path))
    good = "CREATE TABLE a (x INTEGER);"
    bad = "CREATE TABLE b (x INTEGER); INSERT INTO missing VALUES (1);"
    with pytest.raises(sqlite3.OperationalError):
        migrate(conn, [good, bad])
    assert schema_version(conn) == 1
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert tables == {"a"}  # b was rolled back with its migration
    assert not conn.in_transaction


def test_a_newer_database_is_refused(tmp_path: Path) -> None:
    conn = connect(database_path(tmp_path))
    conn.execute(f"PRAGMA user_version = {len(MIGRATIONS) + 1}")
    with pytest.raises(RuntimeError, match="newer than this ORBITAL"):
        migrate(conn)


def test_sqlite_has_full_text_search(tmp_path: Path) -> None:
    """The paper library (R1) searches with FTS5; fail early where it is missing."""
    conn = connect(database_path(tmp_path))
    conn.execute("CREATE VIRTUAL TABLE t USING fts5(body)")
    conn.execute("INSERT INTO t VALUES ('bi-elliptic transfer beyond geostationary orbit')")
    assert conn.execute("SELECT count(*) FROM t WHERE t MATCH 'geostationary'").fetchone()[0] == 1
