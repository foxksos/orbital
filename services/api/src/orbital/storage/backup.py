"""One file holding everything ORBITAL stores, made while it runs, and putting it back.

The database is copied with SQLite's own online backup, so it is consistent
whatever is being written. The files it points at (papers, raw downloads) are
added after it: one that arrives in between is extra, never missing.
"""

from __future__ import annotations

import sqlite3
import tarfile
import tempfile
from pathlib import Path
from typing import IO, Final

from orbital.storage.db import DATABASE_FILE, connect, database_path, migrate

#: What the data directory holds besides the database. Not ``tmp``: unfinished work.
FOLDERS: Final = ("papers", "raw")


class BackupError(Exception):
    """This backup cannot be made or put back."""


def backup(conn: sqlite3.Connection, directory: Path, out: IO[bytes]) -> int:
    """Write a .tar.gz to ``out``; the number of files in it."""
    count = 1
    with (
        tempfile.TemporaryDirectory(dir=directory) as work,
        tarfile.open(fileobj=out, mode="w|gz") as archive,
    ):
        copy = Path(work) / DATABASE_FILE
        target = sqlite3.connect(copy)
        try:
            conn.backup(target)
        finally:
            target.close()
        archive.add(copy, DATABASE_FILE)
        for folder in FOLDERS:
            for path in sorted((directory / folder).rglob("*")):
                if not path.is_file() or path.is_symlink():
                    continue
                try:
                    archive.add(path, path.relative_to(directory).as_posix())
                except FileNotFoundError:
                    continue  # pruned while the backup ran
                count += 1
    return count


def restore(source: IO[bytes], directory: Path) -> int:
    """Put a backup into a data directory that has no database yet; the number of files."""
    if database_path(directory).exists():
        raise BackupError(f"{directory} already holds a database; restore into an empty one.")
    directory.mkdir(parents=True, exist_ok=True)
    count = 0
    with tempfile.TemporaryDirectory(dir=directory) as work:
        staged = Path(work)
        try:
            with tarfile.open(fileobj=source, mode="r|gz") as archive:
                for member in archive:
                    top = member.name.split("/", 1)[0]
                    if not member.isfile() or (member.name != DATABASE_FILE and top not in FOLDERS):
                        raise BackupError(f"not an ORBITAL backup: it holds {member.name!r}")
                    archive.extract(member, staged, filter="data")
                    count += 1
        except (tarfile.TarError, EOFError, OSError) as error:
            raise BackupError(f"cannot read the backup: {error}") from error
        if not (staged / DATABASE_FILE).exists():
            raise BackupError("not an ORBITAL backup: it has no database")
        _check(staged)
        for folder in FOLDERS:
            if (directory / folder).exists():
                raise BackupError(f"{directory / folder} exists; restore into an empty directory.")
        # The database last: until it is in place, nothing uses the rest.
        for name in (*FOLDERS, DATABASE_FILE):
            if (staged / name).exists():
                (staged / name).rename(directory / name)
    return count


def _check(staged: Path) -> None:
    """The database opens, is whole, and is not newer than this ORBITAL."""
    try:
        conn = connect(staged / DATABASE_FILE)
        try:
            result = conn.execute("PRAGMA integrity_check").fetchone()[0]
            if result != "ok":
                raise BackupError(f"the backup's database is damaged: {result}")
            migrate(conn)
            # One plain file again, so that moving it moves all of it.
            conn.execute("PRAGMA journal_mode = DELETE")
        finally:
            conn.close()
    except (sqlite3.Error, RuntimeError) as error:
        raise BackupError(f"cannot use the backup's database: {error}") from error
