"""Backups: everything in one file, made while ORBITAL runs, and put back whole."""

from __future__ import annotations

import io
import tarfile
from pathlib import Path

import pytest

from orbital.cli import main
from orbital.library.store import Library, PaperInput
from orbital.storage import open_database
from orbital.storage.backup import BackupError, backup, restore


def _filled(directory: Path) -> bytes:
    conn = open_database(directory)
    Library(conn, directory).add(PaperInput(title="Transfers", source="local"))
    (directory / "papers" / "ab").mkdir(parents=True)
    (directory / "papers" / "ab" / "x.pdf").write_bytes(b"%PDF")
    (directory / "tmp").mkdir()
    (directory / "tmp" / "half").write_bytes(b"?")
    out = io.BytesIO()
    assert backup(conn, directory, out) == 2  # the write-ahead log is still open: no matter
    conn.close()
    return out.getvalue()


def test_a_backup_comes_back(tmp_path: Path) -> None:
    data = _filled(tmp_path / "a")
    assert restore(io.BytesIO(data), tmp_path / "b") == 2
    conn = open_database(tmp_path / "b")
    assert [p.title for p in Library(conn, tmp_path / "b").all()] == ["Transfers"]
    conn.close()
    assert (tmp_path / "b" / "papers" / "ab" / "x.pdf").read_bytes() == b"%PDF"
    assert sorted(p.name for p in (tmp_path / "b").iterdir()) == ["orbital.db", "papers"]


def test_restore_never_touches_existing_data(tmp_path: Path) -> None:
    data = _filled(tmp_path / "a")
    with pytest.raises(BackupError, match="already holds a database"):
        restore(io.BytesIO(data), tmp_path / "a")
    (tmp_path / "c" / "papers").mkdir(parents=True)
    with pytest.raises(BackupError, match="empty directory"):
        restore(io.BytesIO(data), tmp_path / "c")
    assert not (tmp_path / "c" / "orbital.db").exists()


def _tar(name: str, content: bytes = b"x") -> io.BytesIO:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as archive:
        info = tarfile.TarInfo(name)
        info.size = len(content)
        archive.addfile(info, io.BytesIO(content))
    out.seek(0)
    return out


def test_what_is_not_a_backup_is_refused(tmp_path: Path) -> None:
    data = _filled(tmp_path / "a")
    for source, words in (
        (io.BytesIO(b"no archive"), "cannot read"),
        (io.BytesIO(data[: len(data) // 2]), "cannot read"),
        (_tar("etc/passwd"), "not an ORBITAL backup"),
        (_tar("papers/../../evil"), "cannot read"),
        (_tar("papers/a.pdf"), "no database"),
        (_tar("orbital.db", b"not sqlite" * 200), "cannot use"),
    ):
        with pytest.raises(BackupError, match=words):
            restore(source, tmp_path / "b")
        assert not (tmp_path / "b" / "orbital.db").exists()
    assert not (tmp_path / "evil").exists()


def test_the_commands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ORBITAL_DATA_DIR", str(tmp_path / "one"))
    file = str(tmp_path / "b.tar.gz")
    assert main(["db", "backup", file]) == 0
    assert main(["db", "backup", file]) == 4  # never written over
    assert main(["db", "restore", file]) == 4
    monkeypatch.setenv("ORBITAL_DATA_DIR", str(tmp_path / "two"))
    assert main(["db", "restore", file]) == 0
    assert "1 files restored" in capsys.readouterr().err
