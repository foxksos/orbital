"""SGP4 analysis of catalog satellites: position, ground track, passes over a station.

Every response names the element set it used (and so the snapshot and the
logged download behind it) and the model: SGP4, frames, Earth orientation
data, and what accuracy to expect.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from importlib.metadata import version
from typing import Annotated, Final

import numpy as np
from astropy.time import Time
from fastapi import APIRouter, Path, Query, Request
from pydantic import BaseModel, Field
from sgp4.api import Satrec

from orbital.analysis import frames
from orbital.analysis.passes import (
    MAX_PASS_DAYS,
    MAX_TRACK_MINUTES,
    Pass,
    find_passes,
    ground_track,
)
from orbital.analysis.propagation import (
    PropagationError,
    epoch_age_days,
    omm_fields,
    propagate,
    satrec,
)
from orbital.api.catalog import SnapshotInfo, _info
from orbital.api.guards import problem
from orbital.api.sources import Database
from orbital.catalog.gp import GpRecord
from orbital.catalog.store import Catalog, Snapshot

router = APIRouter(prefix="/v1/analysis", tags=["analysis"])

ACCURACY: Final = (
    "SGP4 is accurate to about 1 km at the element set's epoch; the error grows by a few km a "
    "day, mostly along the track (checked against NASA's ISS ephemeris: SCIENCE.md §6)."
)

NoradId = Annotated[int, Path(ge=1, le=999_999_999, description="NORAD catalog number.")]
SnapshotParam = Annotated[
    int | None, Query(description="A snapshot id (default: the newest holding this satellite).")
]


class AnalysisModel(BaseModel):
    propagator: str
    frames: str
    earth_orientation: str
    accuracy: str


def _model() -> AnalysisModel:
    return AnalysisModel(
        propagator=f"SGP4 (sgp4 {version('sgp4')}, Vallado's implementation), WGS-72, TEME",
        frames=frames.FRAMES,
        earth_orientation=frames.EOP_DATA,
        accuracy=ACCURACY,
    )


class ElementSet(BaseModel):
    norad_id: int
    object_name: str
    object_id: str | None
    regime: str | None
    epoch: datetime
    perigee_km: float | None
    apogee_km: float | None
    inclination_deg: float
    period_min: float | None
    snapshot: SnapshotInfo


class Vector(BaseModel):
    r_km: list[float] = Field(min_length=3, max_length=3)
    v_km_s: list[float] = Field(min_length=3, max_length=3)


class GroundPoint(BaseModel):
    time: datetime
    lat_deg: float
    lon_deg: float
    height_km: float


class StateResponse(BaseModel):
    element_set: ElementSet
    at: datetime
    age_days: float = Field(description="Days from the element set's epoch to this time.")
    teme: Vector
    gcrs: Vector
    ground: GroundPoint
    speed_km_s: float
    model: AnalysisModel


class TrackResponse(BaseModel):
    element_set: ElementSet
    start: datetime
    step_s: float
    points: list[GroundPoint]
    model: AnalysisModel


class Station(BaseModel):
    lat_deg: float
    lon_deg: float
    height_m: float


class PassOut(BaseModel):
    rise: datetime | None = Field(description="Null: already above the threshold at the start.")
    rise_azimuth_deg: float | None
    culmination: datetime
    max_elevation_deg: float
    culmination_azimuth_deg: float
    range_at_culmination_km: float
    set: datetime | None = Field(description="Null: still above the threshold at the end.")
    set_azimuth_deg: float | None
    duration_s: float | None
    age_days: float = Field(description="Element set age at the culmination.")


class PassesResponse(BaseModel):
    element_set: ElementSet
    station: Station
    start: datetime
    days: float
    min_elevation_deg: float
    passes: list[PassOut]
    notes: list[str]
    model: AnalysisModel


# ---------------------------------------------------------------- helpers


def _second(value: datetime) -> datetime:
    """Rounded to the nearest second (pass times are found to one second)."""
    return (value + timedelta(microseconds=500_000)).replace(microsecond=0)


def _element_set(record: GpRecord, snapshot: Snapshot) -> ElementSet:
    return ElementSet(
        norad_id=record.norad_id,
        object_name=record.object_name,
        object_id=record.object_id,
        regime=record.regime,
        epoch=datetime.fromtimestamp(record.epoch_unix, UTC),
        perigee_km=record.perigee_km,
        apogee_km=record.apogee_km,
        inclination_deg=record.inclination_deg,
        period_min=record.period_min,
        snapshot=_info(snapshot),
    )


def _lookup(
    request: Request, conn: Database, norad_id: int, snapshot: int | None
) -> tuple[GpRecord, Snapshot, Satrec]:
    found = Catalog(conn, request.app.state.data_dir).element_set(norad_id, snapshot)
    if found is None:
        where = f"snapshot {snapshot}" if snapshot is not None else "the catalog"
        raise problem(
            404,
            "no_element_set",
            f"There is no element set for {norad_id} in {where}: download a group holding it.",
        )
    record, snap = found
    try:
        return record, snap, satrec(omm_fields(record))
    except PropagationError as error:
        raise problem(422, "sgp4_error", f"SGP4 cannot use this element set: {error}") from error


def _time(value: datetime | None) -> Time:
    when = value or datetime.now(UTC)
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return Time(when.astimezone(UTC).replace(tzinfo=None), scale="utc")


# ---------------------------------------------------------------- endpoints


@router.get(
    "/satellites/{norad_id}/state",
    operation_id="satelliteState",
    summary="Where a satellite is at a time (default: now), by SGP4",
    response_model=StateResponse,
)
def state(
    norad_id: NoradId,
    request: Request,
    conn: Database,
    at: Annotated[datetime | None, Query(description="UTC (default: now).")] = None,
    snapshot: SnapshotParam = None,
) -> StateResponse:
    record, snap, sat = _lookup(request, conn, norad_id, snapshot)
    t = Time([_time(at).isot], scale="utc")
    try:
        states = propagate(sat, t)
    except PropagationError as error:
        raise problem(422, "sgp4_error", f"SGP4 cannot reach this time: {error}") from error
    r_gcrs, v_gcrs = frames.gcrs(states.times, states.r_km, states.v_km_s)
    where = frames.geodetic(frames.itrs(states.times, states.r_km))
    when = states.times[0].to_datetime(timezone=UTC)
    return StateResponse(
        element_set=_element_set(record, snap),
        at=when,
        age_days=float(epoch_age_days(sat, states.times)[0]),
        teme=Vector(r_km=states.r_km[0].tolist(), v_km_s=states.v_km_s[0].tolist()),
        gcrs=Vector(r_km=r_gcrs[0].tolist(), v_km_s=v_gcrs[0].tolist()),
        ground=GroundPoint(
            time=when,
            lat_deg=float(where.lat_deg[0]),
            lon_deg=float(where.lon_deg[0]),
            height_km=float(where.height_km[0]),
        ),
        speed_km_s=float(np.linalg.norm(states.v_km_s[0])),
        model=_model(),
    )


@router.get(
    "/satellites/{norad_id}/track",
    operation_id="satelliteTrack",
    summary="A ground track: sub-satellite points over time, by SGP4",
    response_model=TrackResponse,
)
def track(
    norad_id: NoradId,
    request: Request,
    conn: Database,
    start: Annotated[datetime | None, Query(description="UTC (default: now).")] = None,
    minutes: Annotated[float, Query(gt=0, le=MAX_TRACK_MINUTES)] = 180.0,
    step_s: Annotated[float, Query(ge=5, le=600)] = 30.0,
    snapshot: SnapshotParam = None,
) -> TrackResponse:
    record, snap, sat = _lookup(request, conn, norad_id, snapshot)
    if minutes * 60 / step_s > 5_000:
        raise problem(422, "too_many_points", "Ask for at most 5,000 points (raise step_s).")
    t0 = _time(start)
    try:
        points = ground_track(sat, t0, minutes, step_s)
    except PropagationError as error:
        raise problem(422, "sgp4_error", f"SGP4 cannot reach these times: {error}") from error
    return TrackResponse(
        element_set=_element_set(record, snap),
        start=t0.to_datetime(timezone=UTC),
        step_s=step_s,
        points=[
            GroundPoint(time=p.time, lat_deg=p.lat_deg, lon_deg=p.lon_deg, height_km=p.height_km)
            for p in points
        ],
        model=_model(),
    )


def _pass(p: Pass, age: float) -> PassOut:
    return PassOut(
        rise=_second(p.rise) if p.rise else None,
        rise_azimuth_deg=p.rise_azimuth_deg,
        culmination=_second(p.culmination),
        max_elevation_deg=p.max_elevation_deg,
        culmination_azimuth_deg=p.culmination_azimuth_deg,
        range_at_culmination_km=p.range_at_culmination_km,
        set=_second(p.set) if p.set else None,
        set_azimuth_deg=p.set_azimuth_deg,
        duration_s=round(p.duration_s) if p.duration_s is not None else None,
        age_days=age,
    )


@router.get(
    "/satellites/{norad_id}/passes",
    operation_id="satellitePasses",
    summary="Passes of a satellite over a ground station, by SGP4",
    response_model=PassesResponse,
)
def passes(
    norad_id: NoradId,
    request: Request,
    conn: Database,
    lat: Annotated[float, Query(ge=-90, le=90, description="Degrees, north positive.")],
    lon: Annotated[float, Query(ge=-180, le=180, description="Degrees, east positive.")],
    height_m: Annotated[float, Query(ge=-500, le=9_000)] = 0.0,
    min_elevation: Annotated[float, Query(ge=0, le=89)] = 10.0,
    days: Annotated[float, Query(gt=0, le=MAX_PASS_DAYS)] = 2.0,
    start: Annotated[datetime | None, Query(description="UTC (default: now).")] = None,
    snapshot: SnapshotParam = None,
) -> PassesResponse:
    record, snap, sat = _lookup(request, conn, norad_id, snapshot)
    t0 = _time(start)
    station = frames.Station(lat, lon, height_m)
    try:
        found = find_passes(sat, station, t0, days, min_elevation)
    except PropagationError as error:
        raise problem(422, "sgp4_error", f"SGP4 cannot reach these times: {error}") from error
    ages: list[float] = []
    if found:
        culminations = Time([p.culmination.replace(tzinfo=None) for p in found], scale="utc")
        ages = [float(a) for a in epoch_age_days(sat, culminations)]
    return PassesResponse(
        element_set=_element_set(record, snap),
        station=Station(lat_deg=lat, lon_deg=lon, height_m=height_m),
        start=t0.to_datetime(timezone=UTC),
        days=days,
        min_elevation_deg=min_elevation,
        passes=[_pass(p, age) for p, age in zip(found, ages, strict=True)],
        notes=[
            "Elevations are geometric: refraction lifts objects near the horizon by about 0.5°.",
            "A pass is when the satellite is above the station's horizon threshold, not when it "
            "is sunlit or visible to the eye.",
            "Times further from the element set's epoch are less certain (see the age column).",
        ],
        model=_model(),
    )
