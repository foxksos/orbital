"""Snapshots of CelesTrak groups and the element sets in them.

A snapshot is one download of a group, kept once per content checksum: the
same content served again (CelesTrak's file had not changed, or the local
copy was served within the 2-hour cycle) is the same snapshot. Each group
keeps its newest ``KEEP_SNAPSHOTS``; older ones are dropped with their
downloaded files, while the download log keeps its record of them.
"""

from __future__ import annotations

import csv
import io
import sqlite3
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, fields
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Final, Literal

from orbital.catalog.gp import GpRecord

#: Snapshots kept per group: a day of 2-hourly updates.
KEEP_SNAPSHOTS: Final = 12

SortKey = Literal[
    "name",
    "norad_id",
    "regime",
    "perigee",
    "apogee",
    "inclination",
    "period",
    "eccentricity",
    "epoch",
]
_SORT_COLUMNS: Final[dict[str, str]] = {
    "name": "object_name COLLATE NOCASE",
    "norad_id": "norad_id",
    "regime": "regime",
    "perigee": "perigee_km",
    "apogee": "apogee_km",
    "inclination": "inclination_deg",
    "period": "period_min",
    "eccentricity": "eccentricity",
    "epoch": "epoch_unix",
}
_RECORD_FIELDS: Final = tuple(f.name for f in fields(GpRecord))


class CatalogError(Exception):
    """The catalog cannot do this (unknown snapshot, unreadable download)."""


@dataclass(frozen=True)
class Snapshot:
    id: int
    group_name: str
    fetch_id: int
    url: str
    sha256: str
    downloaded_at: float
    objects: int
    epoch_min: float | None
    epoch_max: float | None


@dataclass
class Filters:
    regime: str | None = None
    inclination_min: float | None = None
    inclination_max: float | None = None
    #: The whole mean orbit within these heights: perigee ≥ min, apogee ≤ max.
    altitude_min_km: float | None = None
    altitude_max_km: float | None = None
    #: Element sets whose epoch is at most this many days before ``now``.
    max_age_days: float | None = None
    #: Name (any part), NORAD catalog number, or international designator (start).
    q: str | None = None


def _snapshot(row: sqlite3.Row) -> Snapshot:
    return Snapshot(**{f.name: row[f.name] for f in fields(Snapshot)})


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class Catalog:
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

    # ------------------------------------------------------------ snapshots

    def snapshot(self, snapshot_id: int) -> Snapshot | None:
        row = self.conn.execute(
            "SELECT * FROM gp_snapshots WHERE id = ?", (snapshot_id,)
        ).fetchone()
        return _snapshot(row) if row else None

    def latest(self, group: str) -> Snapshot | None:
        row = self.conn.execute(
            "SELECT * FROM gp_snapshots WHERE group_name = ? ORDER BY downloaded_at DESC, id DESC "
            "LIMIT 1",
            (group,),
        ).fetchone()
        return _snapshot(row) if row else None

    def snapshots(self, group: str | None = None) -> list[Snapshot]:
        where, params = ("WHERE group_name = ?", (group,)) if group else ("", ())
        rows = self.conn.execute(
            f"SELECT * FROM gp_snapshots {where} ORDER BY downloaded_at DESC, id DESC", params
        ).fetchall()
        return [_snapshot(r) for r in rows]

    def find(self, group: str, sha256: str) -> Snapshot | None:
        row = self.conn.execute(
            "SELECT * FROM gp_snapshots WHERE group_name = ? AND sha256 = ?", (group, sha256)
        ).fetchone()
        return _snapshot(row) if row else None

    def add_snapshot(
        self,
        group: str,
        *,
        fetch_id: int,
        url: str,
        sha256: str,
        downloaded_at: float,
        records: Sequence[GpRecord],
    ) -> Snapshot:
        """Store a download's element sets as a new snapshot of ``group``."""
        epochs = [r.epoch_unix for r in records]
        columns = ", ".join(_RECORD_FIELDS)
        marks = ", ".join("?" for _ in _RECORD_FIELDS)
        with self._transaction():
            cursor = self.conn.execute(
                "INSERT INTO gp_snapshots (group_name, fetch_id, url, sha256, downloaded_at, "
                "objects, epoch_min, epoch_max) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    group,
                    fetch_id,
                    url,
                    sha256,
                    downloaded_at,
                    len(records),
                    min(epochs, default=None),
                    max(epochs, default=None),
                ),
            )
            snapshot_id = int(cursor.lastrowid or 0)
            # A catalog number listed twice keeps its last element set.
            self.conn.executemany(
                f"INSERT OR REPLACE INTO gp_elements (snapshot_id, {columns}) VALUES (?, {marks})",
                [(snapshot_id, *(getattr(r, f) for f in _RECORD_FIELDS)) for r in records],
            )
            count = self.conn.execute(
                "SELECT count(*) FROM gp_elements WHERE snapshot_id = ?", (snapshot_id,)
            ).fetchone()[0]
            self.conn.execute(
                "UPDATE gp_snapshots SET objects = ? WHERE id = ?", (count, snapshot_id)
            )
        snapshot = self.snapshot(snapshot_id)
        assert snapshot is not None
        return snapshot

    def restore(self, snapshot: Snapshot, license: str, records: Sequence[GpRecord]) -> None:
        """Put recorded element sets back under their own snapshot and download numbers.

        For a report's private database: ``snapshot.objects`` stays what the download held,
        though ``records`` may be only the element sets the report used."""
        columns = ", ".join(_RECORD_FIELDS)
        marks = ", ".join("?" for _ in _RECORD_FIELDS)
        with self._transaction():
            self.conn.execute(
                "INSERT OR IGNORE INTO fetches (id, source, url, requested_at, outcome, sha256, "
                "license) VALUES (?, 'celestrak', ?, ?, 'downloaded', ?, ?)",
                (
                    snapshot.fetch_id,
                    snapshot.url,
                    snapshot.downloaded_at,
                    snapshot.sha256,
                    license,
                ),
            )
            names = [f.name for f in fields(Snapshot)]
            self.conn.execute(
                f"INSERT INTO gp_snapshots ({', '.join(names)}) "
                f"VALUES ({', '.join('?' for _ in names)})",
                [getattr(snapshot, n) for n in names],
            )
            self.conn.executemany(
                f"INSERT INTO gp_elements (snapshot_id, {columns}) VALUES (?, {marks})",
                [(snapshot.id, *(getattr(r, f) for f in _RECORD_FIELDS)) for r in records],
            )

    def prune(self, group: str, keep: int = KEEP_SNAPSHOTS) -> list[int]:
        """Drop all but the newest ``keep`` snapshots of a group, and their files."""
        old = self.snapshots(group)[keep:]
        if not old:
            return []
        paths: list[str] = []
        with self._transaction():
            for snapshot in old:
                self.conn.execute("DELETE FROM gp_snapshots WHERE id = ?", (snapshot.id,))
                still_used = self.conn.execute(
                    "SELECT 1 FROM gp_snapshots WHERE sha256 = ?", (snapshot.sha256,)
                ).fetchone()
                if still_used is None:
                    paths += [
                        r[0]
                        for r in self.conn.execute(
                            "SELECT DISTINCT path FROM fetches "
                            "WHERE sha256 = ? AND path IS NOT NULL",
                            (snapshot.sha256,),
                        )
                    ]
        for path in paths:
            if path.startswith("raw/celestrak/"):
                (self.data_dir / path).unlink(missing_ok=True)
        return [s.id for s in old]

    # ------------------------------------------------------------ element sets

    def query(
        self,
        snapshot_id: int,
        filters: Filters | None = None,
        *,
        sort: SortKey = "name",
        descending: bool = False,
        limit: int = 50,
        offset: int = 0,
        now: float | None = None,
    ) -> tuple[list[GpRecord], int]:
        where, params = self._where(snapshot_id, filters or Filters(), now or time.time())
        total = self.conn.execute(
            f"SELECT count(*) FROM gp_elements WHERE {where}", params
        ).fetchone()[0]
        column = _SORT_COLUMNS[sort]
        direction = "DESC" if descending else "ASC"
        rows = self.conn.execute(
            f"SELECT {', '.join(_RECORD_FIELDS)} FROM gp_elements WHERE {where} "
            f"ORDER BY ({column.split()[0]} IS NULL), {column} {direction}, norad_id "
            "LIMIT ? OFFSET ?",
            (*params, limit, offset),
        ).fetchall()
        return [GpRecord(**{f: row[f] for f in _RECORD_FIELDS}) for row in rows], int(total)

    def columns(
        self,
        snapshot_id: int,
        filters: Filters | None,
        names: Sequence[str],
        now: float | None = None,
    ) -> list[sqlite3.Row]:
        """Some columns of every element set that passes the filters (as ``query`` counts them)."""
        unknown = set(names) - set(_RECORD_FIELDS)
        if unknown:
            raise ValueError(f"no such columns: {sorted(unknown)}")
        where, params = self._where(snapshot_id, filters or Filters(), now or time.time())
        return list(
            self.conn.execute(f"SELECT {', '.join(names)} FROM gp_elements WHERE {where}", params)
        )

    def element_set(
        self, norad_id: int, snapshot_id: int | None = None
    ) -> tuple[GpRecord, Snapshot] | None:
        """A satellite's element set: from the given snapshot, else the newest one holding it."""
        where = "e.norad_id = ?" + (" AND e.snapshot_id = ?" if snapshot_id is not None else "")
        params: tuple[int, ...] = (
            (norad_id, snapshot_id) if snapshot_id is not None else (norad_id,)
        )
        row = self.conn.execute(
            f"SELECT e.snapshot_id AS sid, {', '.join('e.' + f for f in _RECORD_FIELDS)} "
            "FROM gp_elements e JOIN gp_snapshots s ON s.id = e.snapshot_id "
            f"WHERE {where} ORDER BY s.downloaded_at DESC, s.id DESC LIMIT 1",
            params,
        ).fetchone()
        if row is None:
            return None
        snapshot = self.snapshot(int(row["sid"]))
        assert snapshot is not None
        return GpRecord(**{f: row[f] for f in _RECORD_FIELDS}), snapshot

    def regime_counts(self, snapshot_id: int) -> dict[str, int]:
        rows = self.conn.execute(
            "SELECT coalesce(regime, 'Unknown') AS kind, count(*) AS n FROM gp_elements "
            "WHERE snapshot_id = ? GROUP BY kind",
            (snapshot_id,),
        ).fetchall()
        return {r["kind"]: int(r["n"]) for r in rows}

    @staticmethod
    def _where(snapshot_id: int, f: Filters, now: float) -> tuple[str, list[object]]:
        clauses = ["snapshot_id = ?"]
        params: list[object] = [snapshot_id]
        if f.regime == "Unknown":
            clauses.append("regime IS NULL")
        elif f.regime:
            clauses.append("regime = ?")
            params.append(f.regime)
        for column, op, value in (
            ("inclination_deg", ">=", f.inclination_min),
            ("inclination_deg", "<=", f.inclination_max),
            ("perigee_km", ">=", f.altitude_min_km),
            ("apogee_km", "<=", f.altitude_max_km),
        ):
            if value is not None:
                clauses.append(f"{column} {op} ?")
                params.append(value)
        if f.max_age_days is not None:
            clauses.append("epoch_unix >= ?")
            params.append(now - f.max_age_days * 86_400)
        text = (f.q or "").strip()
        if text:
            pattern = _escape_like(text)
            clauses.append(
                "(object_name LIKE ? ESCAPE '\\' OR object_id LIKE ? ESCAPE '\\'"
                + (" OR norad_id = ?" if text.isdigit() else "")
                + ")"
            )
            params += [f"%{pattern}%", f"{pattern}%"]
            if text.isdigit():
                params.append(int(text))
        return " AND ".join(clauses), params

    # ------------------------------------------------------------ tracking

    def tracked(self) -> list[str]:
        return [r[0] for r in self.conn.execute("SELECT group_name FROM tracked_groups ORDER BY 1")]

    def track(self, group: str, on: bool = True) -> None:
        if on:
            self.conn.execute(
                "INSERT OR IGNORE INTO tracked_groups (group_name, since) VALUES (?, ?)",
                (group, time.time()),
            )
        else:
            self.conn.execute("DELETE FROM tracked_groups WHERE group_name = ?", (group,))


# ---------------------------------------------------------------- CSV export

CSV_COLUMNS: Final = (
    "norad_id",
    "object_name",
    "object_id",
    "regime",
    "perigee_km",
    "apogee_km",
    "semimajor_axis_km",
    "period_min",
    "inclination_deg",
    "eccentricity",
    "raan_deg",
    "arg_pericenter_deg",
    "mean_anomaly_deg",
    "mean_motion_rev_per_day",
    "bstar",
    "epoch_utc",
    "epoch_age_days",
    # Provenance, on every row: the download each element set came from.
    "group",
    "snapshot_id",
    "fetch_id",
    "downloaded_at_utc",
    "source_url",
    "source_sha256",
    "derived_with",
)


def _iso(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _round(value: float | None, digits: int) -> str:
    return "" if value is None else f"{value:.{digits}f}"


def to_csv(snapshot: Snapshot, records: Sequence[GpRecord], now: float | None = None) -> str:
    """Element sets as CSV, each row carrying where and when its data was downloaded."""
    now = now or time.time()
    derived_with = (
        f"sgp4 {version('sgp4')} initialization, WGS-72; heights above 6378.135 km; "
        "period = 1440 / mean motion"
    )
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for r in records:
        writer.writerow(
            [
                r.norad_id,
                r.object_name,
                r.object_id or "",
                r.regime or "",
                _round(r.perigee_km, 3),
                _round(r.apogee_km, 3),
                _round(r.semimajor_axis_km, 3),
                _round(r.period_min, 4),
                r.inclination_deg,
                r.eccentricity,
                r.raan_deg,
                r.arg_pericenter_deg,
                r.mean_anomaly_deg,
                r.mean_motion,
                "" if r.bstar is None else r.bstar,
                r.epoch,
                _round((now - r.epoch_unix) / 86_400, 3),
                snapshot.group_name,
                snapshot.id,
                snapshot.fetch_id,
                _iso(snapshot.downloaded_at),
                snapshot.url,
                snapshot.sha256,
                derived_with,
            ]
        )
    return out.getvalue()
