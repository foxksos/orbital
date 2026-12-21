"""The satellite catalog: CelesTrak groups, their snapshots, and the element sets in them.

Downloads happen when the user asks for one (``POST .../refresh``) or on
schedule for the groups they track; either way through the download layer,
within CelesTrak's rules. Every element set names the snapshot, and so the
logged download, it came from.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Annotated, Literal, cast

from fastapi import APIRouter, Depends, Path, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field

from orbital.api.guards import download_problem, downloader_for, problem, same_site_only
from orbital.api.sources import Database
from orbital.catalog.gp import REGIMES, GpRecord
from orbital.catalog.groups import GROUPS
from orbital.catalog.refresh import CHECK_EVERY_S, next_download_at, refresh_group
from orbital.catalog.statistics import STALE_DAYS, Histogram, population, scatter
from orbital.catalog.statistics import Cell as StatCell
from orbital.catalog.store import Catalog, CatalogError, Filters, Snapshot, SortKey, to_csv
from orbital.ingest import IngestError

router = APIRouter(prefix="/v1/data", tags=["catalog"], dependencies=[Depends(same_site_only)])

MODEL_NOTE = (
    "GP mean elements for SGP4 (TEME, WGS-72). Perigee and apogee are mean heights above the "
    "WGS-72 equatorial radius (6378.135 km), from SGP4's Brouwer mean semi-major axis; the "
    "period is 1440 / mean motion. Instantaneous altitudes differ by up to some kilometres, "
    "and more as an element set ages."
)

GroupName = Annotated[str, Path(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9-]+$")]
RegimeName = Literal["LEO", "MEO", "GEO", "HEO", "Other", "Unknown"]


# ---------------------------------------------------------------- models


class SnapshotInfo(BaseModel):
    id: int
    group: str
    downloaded_at: datetime = Field(description="When CelesTrak served this data.")
    objects: int
    epoch_min: datetime | None = Field(description="The oldest element set's epoch.")
    epoch_max: datetime | None
    fetch_id: int = Field(description="The download it came from (/v1/fetches).")
    sha256: str
    url: str


class GroupStatus(BaseModel):
    name: str
    title: str
    section: str
    tracked: bool = Field(description="Refreshed on schedule, as CelesTrak updates it.")
    snapshot: SnapshotInfo | None = Field(description="The newest snapshot, if any.")
    next_download_at: datetime | None = Field(
        description="When CelesTrak's rules next allow a download; null: now."
    )


class GroupsResponse(BaseModel):
    groups: list[GroupStatus]
    auto_refresh: bool = Field(description="Whether this ORBITAL refreshes tracked groups.")
    check_every_s: float


class RefreshResponse(BaseModel):
    created: bool = Field(description="False: CelesTrak's data had not changed.")
    outcome: str = Field(description="downloaded, not_modified or cached (served locally).")
    message: str
    snapshot: SnapshotInfo


class TrackingUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tracked: bool


class Satellite(BaseModel):
    norad_id: int
    object_name: str
    object_id: str | None
    regime: str | None
    perigee_km: float | None
    apogee_km: float | None
    semimajor_axis_km: float | None
    period_min: float | None
    inclination_deg: float
    eccentricity: float
    raan_deg: float
    arg_pericenter_deg: float
    mean_anomaly_deg: float
    mean_motion: float = Field(description="rev/day")
    bstar: float | None
    epoch: datetime
    epoch_age_days: float = Field(description="Days from the element set's epoch to now.")


class SatellitesResponse(BaseModel):
    snapshot: SnapshotInfo
    satellites: list[Satellite]
    total: int
    limit: int
    offset: int
    regimes: dict[str, int] = Field(description="Objects per regime in the whole snapshot.")
    model: str


class SnapshotsResponse(BaseModel):
    snapshots: list[SnapshotInfo]


class HistogramOut(BaseModel):
    quantity: str
    unit: str
    scale: Literal["linear", "log"]
    edges: list[float] = Field(
        description="Bin edges: bins are [edge, next edge), the last one closed."
    )
    counts: list[int]
    below: int = Field(description="Objects under the first edge.")
    above: int = Field(description="Objects over the last edge.")
    unknown: int = Field(description="Objects without this value.")


class RegimeCount(BaseModel):
    regime: RegimeName
    count: int
    definition: str


class StatisticsResponse(BaseModel):
    snapshot: SnapshotInfo
    total: int = Field(description="Objects that pass the filters, as the table counts them.")
    regimes: list[RegimeCount] = Field(description="Every regime, in order; they sum to total.")
    altitude_low: HistogramOut
    altitude: HistogramOut
    inclination: HistogramOut
    median_altitude_km: float | None
    stale: int = Field(description=f"Element sets older than {STALE_DAYS:g} days now.")
    model: str


class Cell(BaseModel):
    altitude_min_km: float
    altitude_max_km: float
    inclination_min_deg: float
    inclination_max_deg: float
    count: int


class ScatterResponse(BaseModel):
    snapshot: SnapshotInfo
    total: int = Field(description="Objects that pass the filters, as the table counts them.")
    unknown: int = Field(description="Objects without a mean orbit: counted, not plotted.")
    norad_id: list[int] = Field(description="The plotted objects, by NORAD number.")
    object_name: list[str]
    inclination_deg: list[float]
    mean_altitude_km: list[float] = Field(description="(perigee + apogee) / 2, as the histograms.")
    densest_low: list[Cell] = Field(
        description="The most crowded 25-km x 2° cells of low orbits (100–2,000 km), most first."
    )
    densest_all: list[Cell] = Field(
        description="The most crowded cells of every orbit: ten altitude bins a decade x 2°."
    )
    model: str


# ---------------------------------------------------------------- helpers


def _when(seconds: float | None) -> datetime | None:
    return datetime.fromtimestamp(seconds, UTC) if seconds is not None else None


def _info(s: Snapshot) -> SnapshotInfo:
    return SnapshotInfo(
        id=s.id,
        group=s.group_name,
        downloaded_at=datetime.fromtimestamp(s.downloaded_at, UTC),
        objects=s.objects,
        epoch_min=_when(s.epoch_min),
        epoch_max=_when(s.epoch_max),
        fetch_id=s.fetch_id,
        sha256=s.sha256,
        url=s.url,
    )


def _satellite(r: GpRecord, now: float) -> Satellite:
    return Satellite(
        norad_id=r.norad_id,
        object_name=r.object_name,
        object_id=r.object_id,
        regime=r.regime,
        perigee_km=r.perigee_km,
        apogee_km=r.apogee_km,
        semimajor_axis_km=r.semimajor_axis_km,
        period_min=r.period_min,
        inclination_deg=r.inclination_deg,
        eccentricity=r.eccentricity,
        raan_deg=r.raan_deg,
        arg_pericenter_deg=r.arg_pericenter_deg,
        mean_anomaly_deg=r.mean_anomaly_deg,
        mean_motion=r.mean_motion,
        bstar=r.bstar,
        epoch=datetime.fromtimestamp(r.epoch_unix, UTC),
        epoch_age_days=(now - r.epoch_unix) / 86_400,
    )


def _group(name: str) -> str:
    if name not in GROUPS:
        raise problem(404, "unknown_group", f"CelesTrak has no group {name!r} in ORBITAL's list.")
    return name


def _status(catalog: Catalog, name: str, tracked: set[str], now: float) -> GroupStatus:
    group = GROUPS[name]
    latest = catalog.latest(name)
    return GroupStatus(
        name=name,
        title=group.title,
        section=group.section,
        tracked=name in tracked,
        snapshot=_info(latest) if latest else None,
        next_download_at=_when(next_download_at(catalog.conn, name, now)),
    )


def _catalog(request: Request, conn: Database) -> Catalog:
    return Catalog(conn, request.app.state.data_dir)


def _snapshot_for(catalog: Catalog, group: str | None, snapshot_id: int | None) -> Snapshot:
    if snapshot_id is not None:
        found = catalog.snapshot(snapshot_id)
        if found is None:
            raise problem(404, "no_snapshot", f"There is no snapshot {snapshot_id}.")
        return found
    name = _group(group or "")
    latest = catalog.latest(name)
    if latest is None:
        raise problem(
            404, "no_snapshot", f"No snapshot of {GROUPS[name].title} yet: download it first."
        )
    return latest


class _Query(BaseModel):
    group: str | None
    snapshot: int | None
    filters: Filters
    sort: SortKey = "name"
    descending: bool = False
    #: When the question is asked (Unix time): ages count from here. A report fixes it.
    now: float = Field(default_factory=time.time)

    model_config = ConfigDict(arbitrary_types_allowed=True)


def _query(
    group: Annotated[str | None, Query(max_length=40, description="CelesTrak group.")] = None,
    snapshot: Annotated[
        int | None, Query(description="A snapshot id (default: the newest).")
    ] = None,
    regime: RegimeName | None = None,
    inclination_min: Annotated[float | None, Query(ge=0, le=180)] = None,
    inclination_max: Annotated[float | None, Query(ge=0, le=180)] = None,
    altitude_min_km: Annotated[
        float | None, Query(ge=-7000, le=10_000_000, description="Mean perigee at least this.")
    ] = None,
    altitude_max_km: Annotated[
        float | None, Query(ge=-7000, le=10_000_000, description="Mean apogee at most this.")
    ] = None,
    max_age_days: Annotated[float | None, Query(gt=0, le=100_000)] = None,
    q: Annotated[
        str | None, Query(max_length=100, description="Name, NORAD id or COSPAR id.")
    ] = None,
    sort: SortKey = "name",
    order: Literal["asc", "desc"] = "asc",
) -> _Query:
    return _Query(
        group=group,
        snapshot=snapshot,
        filters=Filters(
            regime=regime,
            inclination_min=inclination_min,
            inclination_max=inclination_max,
            altitude_min_km=altitude_min_km,
            altitude_max_km=altitude_max_km,
            max_age_days=max_age_days,
            q=q,
        ),
        sort=sort,
        descending=order == "desc",
    )


CatalogQuery = Annotated[_Query, Depends(_query)]


# ---------------------------------------------------------------- groups


@router.get(
    "/groups",
    operation_id="listGroups",
    summary="CelesTrak groups, their newest snapshots and when a download is allowed",
    response_model=GroupsResponse,
)
def list_groups(request: Request, conn: Database) -> GroupsResponse:
    catalog = _catalog(request, conn)
    tracked = set(catalog.tracked())
    now = time.time()
    return GroupsResponse(
        groups=[_status(catalog, name, tracked, now) for name in GROUPS],
        auto_refresh=getattr(request.app.state, "refresher", None) is not None,
        check_every_s=CHECK_EVERY_S,
    )


@router.post(
    "/groups/{group}/refresh",
    operation_id="refreshGroup",
    summary="Download a group now (within CelesTrak's rules: once per 2-hour update)",
    response_model=RefreshResponse,
    responses={
        429: {"description": "CelesTrak's rules forbid a request now (see Retry-After)."},
        502: {"description": "CelesTrak failed or sent data ORBITAL cannot read."},
    },
)
def refresh(group: GroupName, request: Request, conn: Database) -> RefreshResponse:
    name = _group(group)
    with downloader_for(request, conn) as downloader:
        try:
            result = refresh_group(_catalog(request, conn), downloader, name)
        except (IngestError, CatalogError) as error:
            raise download_problem(error) from error
    return RefreshResponse(
        created=result.created,
        outcome=result.outcome,
        message=result.message,
        snapshot=_info(result.snapshot),
    )


@router.put(
    "/groups/{group}/tracking",
    operation_id="setGroupTracking",
    summary="Refresh a group on schedule, or stop",
    response_model=GroupStatus,
)
def set_tracking(
    group: GroupName, body: TrackingUpdate, request: Request, conn: Database
) -> GroupStatus:
    name = _group(group)
    catalog = _catalog(request, conn)
    catalog.track(name, body.tracked)
    return _status(catalog, name, set(catalog.tracked()), time.time())


# ---------------------------------------------------------------- element sets


@router.get(
    "/satellites",
    operation_id="listSatellites",
    summary="Element sets of a snapshot, filtered, sorted and paged",
    response_model=SatellitesResponse,
)
def list_satellites(
    request: Request,
    conn: Database,
    query: CatalogQuery,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SatellitesResponse:
    catalog = _catalog(request, conn)
    snapshot = _snapshot_for(catalog, query.group, query.snapshot)
    now = query.now
    rows, total = catalog.query(
        snapshot.id,
        query.filters,
        sort=query.sort,
        descending=query.descending,
        limit=limit,
        offset=offset,
        now=now,
    )
    return SatellitesResponse(
        snapshot=_info(snapshot),
        satellites=[_satellite(r, now) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
        regimes=catalog.regime_counts(snapshot.id),
        model=MODEL_NOTE,
    )


@router.get(
    "/satellites.csv",
    operation_id="exportSatellites",
    summary="The filtered element sets as CSV, every row with its provenance",
    response_class=PlainTextResponse,
    responses={200: {"content": {"text/csv": {}}}},
)
def export_satellites(request: Request, conn: Database, query: CatalogQuery) -> PlainTextResponse:
    catalog = _catalog(request, conn)
    snapshot = _snapshot_for(catalog, query.group, query.snapshot)
    now = query.now
    rows, _ = catalog.query(
        snapshot.id,
        query.filters,
        sort=query.sort,
        descending=query.descending,
        limit=1_000_000,
        now=now,
    )
    stamp = datetime.fromtimestamp(snapshot.downloaded_at, UTC).strftime("%Y%m%dT%H%MZ")
    filename = f"celestrak-{snapshot.group_name}-{stamp}.csv"
    return PlainTextResponse(
        to_csv(snapshot, rows, now),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


REGIME_DEFINITIONS: dict[str, str] = {
    "LEO": "Apogee below 2,000 km.",
    "MEO": "Perigee at or above 2,000 km, apogee below 35,786 km.",
    "GEO": "Geosynchronous: 0.99 to 1.01 revolutions a day, eccentricity under 0.01.",
    "HEO": "Highly elliptical: eccentricity 0.25 or more.",
    "Other": "The rest: beyond GEO, or moderately eccentric across regimes.",
    "Unknown": "No mean perigee and apogee (SGP4 could not use the element set).",
}
ALTITUDE_NOTE = (
    "Mean altitude, (perigee + apogee) / 2: the semi-major axis less the WGS-72 equatorial "
    "radius, from SGP4's mean elements. For an eccentric orbit it is not where the object "
    "spends its time."
)


def _histogram(
    h: Histogram, quantity: str, unit: str, scale: Literal["linear", "log"]
) -> HistogramOut:
    return HistogramOut(
        quantity=quantity,
        unit=unit,
        scale=scale,
        edges=list(h.edges),
        counts=list(h.counts),
        below=h.below,
        above=h.above,
        unknown=h.unknown,
    )


@router.get(
    "/statistics",
    operation_id="catalogStatistics",
    summary="Population statistics of the filtered element sets: regimes, altitude, inclination",
    response_model=StatisticsResponse,
)
def catalog_statistics(request: Request, conn: Database, query: CatalogQuery) -> StatisticsResponse:
    catalog = _catalog(request, conn)
    snapshot = _snapshot_for(catalog, query.group, query.snapshot)
    p = population(catalog, snapshot.id, query.filters, now=query.now)
    return StatisticsResponse(
        snapshot=_info(snapshot),
        total=p.total,
        regimes=[
            RegimeCount(
                regime=cast(RegimeName, name), count=count, definition=REGIME_DEFINITIONS[name]
            )
            for name, count in p.regimes.items()
        ],
        altitude_low=_histogram(p.altitude_low, "mean altitude", "km", "linear"),
        altitude=_histogram(p.altitude, "mean altitude", "km", "log"),
        inclination=_histogram(p.inclination, "inclination", "deg", "linear"),
        median_altitude_km=p.median_altitude_km,
        stale=p.stale,
        model=f"{ALTITUDE_NOTE} {MODEL_NOTE}",
    )


def _cell(c: StatCell) -> Cell:
    return Cell(
        altitude_min_km=c.altitude_min_km,
        altitude_max_km=c.altitude_max_km,
        inclination_min_deg=c.inclination_min_deg,
        inclination_max_deg=c.inclination_max_deg,
        count=c.count,
    )


@router.get(
    "/scatter",
    operation_id="catalogScatter",
    summary="Inclination and mean altitude of every filtered element set, and where they crowd",
    response_model=ScatterResponse,
)
def catalog_scatter(request: Request, conn: Database, query: CatalogQuery) -> ScatterResponse:
    catalog = _catalog(request, conn)
    snapshot = _snapshot_for(catalog, query.group, query.snapshot)
    s = scatter(catalog, snapshot.id, query.filters, now=query.now)
    return ScatterResponse(
        snapshot=_info(snapshot),
        total=s.total,
        unknown=s.unknown,
        norad_id=list(s.norad_id),
        object_name=list(s.object_name),
        inclination_deg=list(s.inclination_deg),
        mean_altitude_km=list(s.mean_altitude_km),
        densest_low=[_cell(c) for c in s.densest_low],
        densest_all=[_cell(c) for c in s.densest_all],
        model=f"{ALTITUDE_NOTE} {MODEL_NOTE}",
    )


@router.get(
    "/snapshots",
    operation_id="listSnapshots",
    summary="Snapshots kept, newest first",
    response_model=SnapshotsResponse,
)
def list_snapshots(
    request: Request,
    conn: Database,
    group: Annotated[str | None, Query(max_length=40)] = None,
) -> SnapshotsResponse:
    if group is not None:
        _group(group)
    return SnapshotsResponse(snapshots=[_info(s) for s in _catalog(request, conn).snapshots(group)])


assert set(REGIMES) | {"Unknown"} == set(RegimeName.__args__)  # type: ignore[attr-defined]
