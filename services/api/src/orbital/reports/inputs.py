"""What a report is made from, recorded in full.

Snapshots are pruned after a day or so of updates and papers can be edited or
removed, so a report does not point at them: it keeps the element sets it
used, exactly (floats as their shortest exact decimal), the download each came
from, and the bibliographic record of each cited paper (never the user's
private notes or tags on it).
"""

from __future__ import annotations

import csv
import io
import sqlite3
from dataclasses import asdict, dataclass, fields
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Final, Literal, get_type_hints

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from orbital.analysis.passes import MAX_PASS_DAYS
from orbital.catalog.gp import GpRecord
from orbital.catalog.groups import GROUPS
from orbital.catalog.store import Catalog, Filters, Snapshot
from orbital.library.store import Library, Paper

#: The layout of ``inputs/report.json`` and ``inputs/element-sets.csv``.
FORMAT: Final = 1
MAX_TOF_S: Final = 10 * 86_400.0

RegimeName = Literal["LEO", "MEO", "GEO", "HEO", "Other", "Unknown"]
NoradId = Annotated[int, Field(ge=1, le=999_999_999)]


class ReportError(Exception):
    """This report cannot be made, or this is not a report ORBITAL can read."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StationSpec(_Strict):
    lat_deg: float = Field(ge=-90, le=90)
    lon_deg: float = Field(ge=-180, le=180)
    height_m: float = Field(default=0.0, ge=-500, le=9_000)
    days: float = Field(default=2.0, gt=0, le=MAX_PASS_DAYS)
    min_elevation_deg: float = Field(default=10.0, ge=0, le=89)


class TransferSpec(_Strict):
    to: NoradId
    depart: datetime | None = Field(default=None, description="UTC (default: the report's time).")
    tof_min_s: float | None = Field(default=None, gt=0, le=MAX_TOF_S)
    tof_max_s: float | None = Field(default=None, gt=0, le=MAX_TOF_S)


class _Common(_Strict):
    title: str | None = Field(default=None, max_length=200)
    notes: str = Field(
        default="", max_length=20_000, description="Your own text, as Markdown, near the top."
    )
    at: datetime | None = Field(
        default=None, description="The time the report speaks of, UTC (default: now)."
    )
    papers: list[int] = Field(
        default_factory=list, max_length=100, description="Library papers to cite, by id."
    )


class SatelliteSpec(_Common):
    kind: Literal["satellite"] = "satellite"
    norad_id: NoradId
    station: StationSpec | None = Field(default=None, description="Adds the passes over it.")
    transfer: TransferSpec | None = Field(default=None, description="Adds a Lambert sweep.")


class PopulationSpec(_Common):
    kind: Literal["population"] = "population"
    group: str = Field(default="active", max_length=40)
    snapshot: int | None = Field(default=None, description="Default: the group's newest.")
    regime: RegimeName | None = None
    inclination_min: float | None = Field(default=None, ge=0, le=180)
    inclination_max: float | None = Field(default=None, ge=0, le=180)
    altitude_min_km: float | None = Field(default=None, ge=-7000, le=10_000_000)
    altitude_max_km: float | None = Field(default=None, ge=-7000, le=10_000_000)
    max_age_days: float | None = Field(default=None, gt=0, le=100_000)
    q: str | None = Field(default=None, max_length=100)

    def filters(self) -> Filters:
        return Filters(**{f.name: getattr(self, f.name) for f in fields(Filters)})


ReportSpec = Annotated[SatelliteSpec | PopulationSpec, Field(discriminator="kind")]


class Download(_Strict):
    """A CelesTrak snapshot as the catalog recorded it."""

    id: int
    group_name: str
    fetch_id: int
    url: str
    sha256: str
    downloaded_at: float
    objects: int
    epoch_min: float | None
    epoch_max: float | None
    license: str

    def snapshot(self) -> Snapshot:
        return Snapshot(**self.model_dump(exclude={"license"}))


class PaperRecord(_Strict):
    """A cited paper's bibliographic record, as it stood."""

    title: str
    source: Literal["local", "arxiv", "ntrs"]
    authors: list[str]
    year: int | None
    venue: str | None
    doi: str | None
    arxiv_id: str | None
    ntrs_id: str | None
    report_number: str | None
    source_url: str | None
    doc_type: str | None

    def paper(self) -> Paper:
        blank: dict[str, Any] = dict.fromkeys(Paper.__dataclass_fields__)
        blank.update(id=0, tags=[], notes="", text_status="", added_at=0.0, updated_at=0.0)
        return Paper(**{**blank, **self.model_dump()})


class Recorded(_Strict):
    """``inputs/report.json``."""

    format: Literal[1] = FORMAT
    report: ReportSpec
    snapshots: list[Download]
    papers: list[PaperRecord]


@dataclass(frozen=True)
class Inputs:
    recorded: Recorded
    #: (snapshot id, element set), by snapshot and NORAD number.
    element_sets: tuple[tuple[int, GpRecord], ...]

    def report_json(self) -> str:
        return self.recorded.model_dump_json(indent=2) + "\n"

    def element_sets_csv(self) -> str:
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["snapshot_id", *_COLUMNS])
        for snapshot_id, record in self.element_sets:
            values = asdict(record)
            writer.writerow([snapshot_id, *(_write(values[c]) for c in _COLUMNS)])
        return out.getvalue()

    @staticmethod
    def parse(report_json: str, element_sets_csv: str) -> Inputs:
        try:
            recorded = Recorded.model_validate_json(report_json)
        except ValidationError as error:
            first = error.errors()[0]
            where = ".".join(str(part) for part in first["loc"])
            raise ReportError(f"inputs/report.json: {where}: {first['msg']}") from error
        reader = csv.reader(io.StringIO(element_sets_csv, newline=""))
        if next(reader, None) != ["snapshot_id", *_COLUMNS]:
            raise ReportError("inputs/element-sets.csv does not have the columns of format 1.")
        sets: list[tuple[int, GpRecord]] = []
        for line, row in enumerate(reader, start=2):
            try:
                values = {c: _read(c, v) for c, v in zip(_COLUMNS, row[1:], strict=True)}
                sets.append((int(row[0]), GpRecord(**values)))
            except (ValueError, IndexError) as error:
                raise ReportError(f"inputs/element-sets.csv, record {line}: {error}") from error
        return Inputs(recorded, tuple(sets))


_COLUMNS: Final = tuple(f.name for f in fields(GpRecord))
_TYPES: Final = get_type_hints(GpRecord)


def _write(value: object) -> str:
    # repr is the shortest decimal that reads back as the same float.
    return "" if value is None else repr(value) if isinstance(value, float) else str(value)


def _read(column: str, text: str) -> Any:
    kind = _TYPES[column]
    if text == "" and kind is not str:
        if type(None) in getattr(kind, "__args__", ()):
            return None
        raise ValueError(f"{column} is empty")
    base = next((t for t in (float, int) if t is kind or t in getattr(kind, "__args__", ())), str)
    return base(text)


def _utc(value: datetime) -> datetime:
    """UTC to the second: what the report writes is what it was computed for."""
    aware = value if value.tzinfo else value.replace(tzinfo=UTC)
    return aware.astimezone(UTC).replace(microsecond=0)


def freeze(
    spec: SatelliteSpec | PopulationSpec,
    conn: sqlite3.Connection,
    data_dir: Path,
    now: datetime | None = None,
) -> Inputs:
    """Copy what the report needs out of the database, with nothing left to default."""
    catalog = Catalog(conn, data_dir)
    at = _utc(spec.at or now or datetime.now(UTC))
    title = " ".join((spec.title or "").split())
    sets: list[tuple[Snapshot, GpRecord]]
    if isinstance(spec, SatelliteSpec):
        wanted = [spec.norad_id]
        if spec.transfer is not None:
            if spec.transfer.to == spec.norad_id:
                raise ReportError("Choose another satellite to transfer to.")
            wanted.append(spec.transfer.to)
        sets = []
        for norad_id in wanted:
            found = catalog.element_set(norad_id)
            if found is None:
                raise ReportError(
                    f"There is no element set for {norad_id} in the catalog: "
                    "download a group holding it."
                )
            sets.append((found[1], found[0]))
        transfer = spec.transfer and spec.transfer.model_copy(
            update={"depart": _utc(spec.transfer.depart) if spec.transfer.depart else at}
        )
        spec = spec.model_copy(update={"transfer": transfer})
        title = title or sets[0][1].object_name
    else:
        if spec.group not in GROUPS:
            raise ReportError(f"CelesTrak has no group {spec.group!r} in ORBITAL's list.")
        snapshot = (
            catalog.snapshot(spec.snapshot)
            if spec.snapshot is not None
            else catalog.latest(spec.group)
        )
        if snapshot is None or snapshot.group_name != spec.group:
            which = "" if spec.snapshot is None else f" {spec.snapshot}"
            raise ReportError(f"There is no snapshot{which} of {spec.group}: download it first.")
        records, total = catalog.query(
            snapshot.id, spec.filters(), limit=1_000_000, now=at.timestamp()
        )
        if not total:
            raise ReportError("No objects match these filters.")
        sets = [(snapshot, r) for r in records]
        spec = spec.model_copy(update={"snapshot": snapshot.id})
        title = title or f"Population of {GROUPS[spec.group].title}"
    library = Library(conn, data_dir)
    papers: list[PaperRecord] = []
    for paper_id in dict.fromkeys(spec.papers):
        paper = library.get(paper_id)
        if paper is None:
            raise ReportError(f"There is no paper {paper_id} in the library.")
        papers.append(PaperRecord(**{f: getattr(paper, f) for f in PaperRecord.model_fields}))
    snapshots = {s.id: s for s, _ in sets}
    recorded = Recorded(
        report=spec.model_copy(update={"at": at, "title": title}),
        snapshots=[
            Download(**asdict(s), license=_license(conn, s.fetch_id))
            for _, s in sorted(snapshots.items())
        ],
        papers=papers,
    )
    ordered = sorted(((s.id, r) for s, r in sets), key=lambda p: (p[0], p[1].norad_id))
    return Inputs(recorded, tuple(ordered))


def _license(conn: sqlite3.Connection, fetch_id: int) -> str:
    row = conn.execute("SELECT license FROM fetches WHERE id = ?", (fetch_id,)).fetchone()
    return str(row[0]) if row else ""


SPEC: Final[TypeAdapter[SatelliteSpec | PopulationSpec]] = TypeAdapter(ReportSpec)
