"""SGP4 analysis of catalog satellites: position, ground track, passes over a station.

Every response names the element set it used (and so the snapshot and the
logged download behind it) and the model: SGP4, frames, Earth orientation
data, and what accuracy to expect.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from importlib.metadata import version
from typing import Annotated, Final

import numpy as np
from astropy import units as u
from astropy.time import Time
from fastapi import APIRouter, Path, Query, Request
from pydantic import BaseModel, Field
from sgp4.api import Satrec

from orbital.analysis import frames
from orbital.analysis.ephemeris import MAX_HOURS, SampleLimitError, sample
from orbital.analysis.lambert import MAX_REVOLUTIONS, MIN_ALTITUDE_M, Transfer, cheapest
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
from orbital.core import j2

router = APIRouter(prefix="/v1/analysis", tags=["analysis"])

ACCURACY: Final = (
    "SGP4 is accurate to about 1 km at the element set's epoch; the error grows by a few km a "
    "day, mostly along the track (checked against NASA's ISS ephemeris: SCIENCE.md §6)."
)

#: A node within this rate of the Sun's counts as sun-synchronous (2% of 0.9856 °/day).
SSO_TOLERANCE_DEG_PER_DAY: Final = 0.02
#: Below this eccentricity the perigee, and so its rotation, is hardly defined.
CIRCULAR_ECCENTRICITY: Final = 0.001
SGP4_DEG_PER_DAY: Final = 180.0 / math.pi * 1440.0  # SGP4's rates are in radians a minute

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


class EphemerisResponse(BaseModel):
    """TEME states on a regular grid, for interpolation (cubic Hermite with the velocities)."""

    element_set: ElementSet
    frame: str = Field(description="TEME: SGP4's frame. Rotate by GMST (IAU 1982) to the Earth.")
    start: datetime = Field(description="The time of t_s = 0 (UTC).")
    step_s: float
    t_s: list[float] = Field(description="Seconds from start; times SGP4 cannot reach left out.")
    r_km: list[list[float]] = Field(description="SGP4 positions, to the metre.")
    v_km_s: list[list[float]] = Field(
        description=(
            "The time derivative of the positions (central difference of SGP4, +-0.5 s): what "
            "Hermite interpolation needs. SGP4's own velocity output differs from it by a few "
            "cm/s in low orbit and up to about 15 m/s for deep-space orbits."
        )
    )
    interpolation_error_m: float = Field(
        description=(
            "Largest distance between cubic Hermite interpolation of these states and SGP4 "
            "itself, at three points in every interval."
        )
    )
    model: AnalysisModel


class MeanElements(BaseModel):
    """SGP4's Brouwer mean elements at the element set's epoch (TEME)."""

    semi_major_axis_km: float
    eccentricity: float
    inclination_deg: float
    raan_deg: float
    arg_perigee_deg: float


class J2Rates(BaseModel):
    raan_deg_per_day: float = Field(description="Nodal regression: negative turns westward.")
    arg_perigee_deg_per_day: float
    mean_motion_deg_per_day: float = Field(description="The mean anomaly's rate, with J2.")
    kepler_mean_motion_deg_per_day: float = Field(description="sqrt(mu / a^3), without J2.")
    nodal_cycle_days: float | None = Field(
        description="Days for the node to turn 360°; null: it stands still (a polar orbit)."
    )
    apsidal_cycle_days: float | None = Field(
        description="Days for the perigee to turn 360°; null: it stands still (critical "
        "inclination)."
    )


class Sgp4Rates(BaseModel):
    raan_deg_per_day: float
    arg_perigee_deg_per_day: float
    deep_space: bool = Field(
        description="Deep-space SGP4 (period of 225 min or more) also applies the Sun's and the "
        "Moon's gravity, whose rates are not included here."
    )


class SunRelation(BaseModel):
    sun_deg_per_day: float = Field(description="The mean Sun's motion: 360° a tropical year.")
    sun_synchronous_inclination_deg: float | None = Field(
        description="The inclination at which this orbit's size and shape would be "
        "sun-synchronous; null when J2 is too weak at this size."
    )
    sun_synchronous: bool = Field(
        description=f"The node follows the Sun to within {SSO_TOLERANCE_DEG_PER_DAY} °/day "
        "(by SGP4's rate)."
    )
    mltan_hours: float = Field(
        description="Mean local time of the ascending node at the element set's epoch, hours."
    )
    mltan_drift_min_per_day: float = Field(
        description="How the node's local time drifts, minutes a day (by SGP4's rate)."
    )


class RateCurves(BaseModel):
    """J2's rates at this orbit's size and shape, across inclinations."""

    inclination_deg: list[float] = Field(description="0° to 180°, 1° apart.")
    raan_deg_per_day: list[float]
    arg_perigee_deg_per_day: list[float]


class DriftResponse(BaseModel):
    element_set: ElementSet
    mean_elements: MeanElements
    j2: J2Rates = Field(description="First-order J2 secular rates (closed form, SI constants).")
    sgp4: Sgp4Rates = Field(description="SGP4's own secular rates (J2, J2 squared and J4).")
    sun: SunRelation
    curves: RateCurves = Field(
        description="First-order J2 rates at this mean semi-major axis and eccentricity for every "
        "inclination: where the orbit sits among its neighbours."
    )
    critical_inclination_deg: float = Field(
        description="Where the perigee stands still: 63.43° (prograde) or 116.57° (retrograde)."
    )
    notes: list[str]
    model: AnalysisModel


class LambertPoint(BaseModel):
    tof_s: float = Field(description="Time of flight.")
    arrival: datetime
    delta_v_ms: float = Field(description="Both burns: leaving, then matching the target.")
    delta_v1_ms: float
    delta_v2_ms: float
    revolutions: int = Field(description="Whole turns about the Earth before arrival.")
    branch: str = Field(description="direct, or for whole turns the low or high path.")
    transfer_angle_deg: float
    min_altitude_km: float = Field(description="The arc's lowest point above the equator radius.")
    safe: bool = Field(description=f"The arc stays above {MIN_ALTITUDE_M / 1e3:.0f} km.")


class LambertResponse(BaseModel):
    from_element_set: ElementSet
    to_element_set: ElementSet
    depart: datetime
    prograde: bool = Field(description="The arcs go the way the departing satellite moves.")
    points: list[LambertPoint] = Field(description="One per time of flight that has an arc.")
    failed: int = Field(
        description="Times of flight without an arc: collinear positions, or SGP4 could not "
        "place the target."
    )
    best: LambertPoint | None = Field(description="The least Δv among the safe arcs.")
    notes: list[str]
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


@router.get(
    "/satellites/{norad_id}/ephemeris",
    operation_id="satelliteEphemeris",
    summary="SGP4 states on a regular grid, for animation in the 3D view",
    response_model=EphemerisResponse,
)
def ephemeris(
    norad_id: NoradId,
    request: Request,
    conn: Database,
    start: Annotated[datetime | None, Query(description="UTC (default: now).")] = None,
    hours: Annotated[float, Query(gt=0, le=MAX_HOURS)] = 72.0,
    step_s: Annotated[
        float | None, Query(ge=10, le=900, description="Default: adapted to the orbit.")
    ] = None,
    pad: Annotated[
        bool, Query(description="Add half a period before and after (to draw the orbit).")
    ] = True,
    snapshot: SnapshotParam = None,
) -> EphemerisResponse:
    record, snap, sat = _lookup(request, conn, norad_id, snapshot)
    try:
        eph = sample(sat, _time(start), hours, step_s, pad)
    except SampleLimitError as error:
        raise problem(422, "too_many_samples", str(error)) from error
    except PropagationError as error:
        raise problem(422, "sgp4_error", f"SGP4 cannot reach these times: {error}") from error
    return EphemerisResponse(
        element_set=_element_set(record, snap),
        frame="TEME",
        start=eph.start.to_datetime(timezone=UTC),
        step_s=eph.step_s,
        t_s=[round(float(t), 3) for t in eph.t_s],
        # Already rounded to metres and mm/s: finer than SGP4 means anything.
        r_km=eph.r_km.tolist(),
        v_km_s=eph.v_km_s.tolist(),
        interpolation_error_m=math.ceil(eph.interpolation_error_km * 10_000) / 10,
        model=_model(),
    )


@router.get(
    "/satellites/{norad_id}/drift",
    operation_id="satelliteDrift",
    summary="How the orbit's plane and perigee turn under J2, and where its node is from the Sun",
    response_model=DriftResponse,
)
def drift(
    norad_id: NoradId, request: Request, conn: Database, snapshot: SnapshotParam = None
) -> DriftResponse:
    record, snap, sat = _lookup(request, conn, norad_id, snapshot)
    a_km = float(sat.a * sat.radiusearthkm)  # Brouwer mean semi-major axis
    rates = j2.secular_rates(a_km * 1e3, sat.ecco, sat.inclo)
    node = float(sat.nodedot * SGP4_DEG_PER_DAY)
    perigee = float(sat.argpdot * SGP4_DEG_PER_DAY)
    sun = j2.deg_per_day(j2.SUN_RATE_RAD_S)
    sso = j2.sun_synchronous_inclination(a_km * 1e3, sat.ecco)
    # TEME's x axis is the mean equinox, from which GMST is measured: the node's mean local
    # time is UT + (node - GMST) / 15.
    epoch = Time(datetime.fromtimestamp(record.epoch_unix, UTC).replace(tzinfo=None), scale="utc")
    ut_hours = (float(epoch.utc.mjd) % 1.0) * 24.0
    mltan = (ut_hours + (record.raan_deg - float(frames.gmst_deg(epoch))) / 15.0) % 24.0
    deep = sat.method == "d"
    notes = [
        "Rates of mean elements: the osculating elements also oscillate about them, by up to "
        "some hundredths of a degree in low orbit.",
    ]
    if deep:
        notes.append(
            "Beyond 225-minute periods the Sun and Moon turn the orbit too; at geostationary "
            "distance and beyond they can outweigh J2. Neither rate here includes them."
        )
    if record.eccentricity < CIRCULAR_ECCENTRICITY:
        notes.append(
            "The orbit is nearly circular: its perigee, and so the perigee's rotation, is "
            "hardly defined."
        )
    critical = j2.CRITICAL_INCLINATION_DEG
    grid = [float(i) for i in range(181)]
    curve = [j2.secular_rates(a_km * 1e3, sat.ecco, math.radians(i)) for i in grid]
    return DriftResponse(
        element_set=_element_set(record, snap),
        mean_elements=MeanElements(
            semi_major_axis_km=a_km,
            eccentricity=float(sat.ecco),
            inclination_deg=math.degrees(sat.inclo),
            raan_deg=record.raan_deg,
            arg_perigee_deg=record.arg_pericenter_deg,
        ),
        j2=J2Rates(
            raan_deg_per_day=j2.deg_per_day(rates.raan),
            arg_perigee_deg_per_day=j2.deg_per_day(rates.arg_perigee),
            mean_motion_deg_per_day=j2.deg_per_day(rates.mean_anomaly),
            kepler_mean_motion_deg_per_day=j2.deg_per_day(rates.mean_motion),
            nodal_cycle_days=j2.cycle_days(rates.raan),
            apsidal_cycle_days=j2.cycle_days(rates.arg_perigee),
        ),
        sgp4=Sgp4Rates(raan_deg_per_day=node, arg_perigee_deg_per_day=perigee, deep_space=deep),
        sun=SunRelation(
            sun_deg_per_day=sun,
            sun_synchronous_inclination_deg=None if sso is None else math.degrees(sso),
            sun_synchronous=abs(node - sun) <= SSO_TOLERANCE_DEG_PER_DAY,
            mltan_hours=mltan,
            mltan_drift_min_per_day=(node - sun) / 15.0 * 60.0,
        ),
        curves=RateCurves(
            inclination_deg=grid,
            raan_deg_per_day=[j2.deg_per_day(c.raan) for c in curve],
            arg_perigee_deg_per_day=[j2.deg_per_day(c.arg_perigee) for c in curve],
        ),
        critical_inclination_deg=critical if record.inclination_deg <= 90 else 180.0 - critical,
        notes=notes,
        model=_model(),
    )


#: The longest flight a sweep covers.
MAX_TOF_S: Final = 10 * 86_400.0


def _point(transfer: Transfer, tof: float, depart: Time) -> LambertPoint:
    arrival = (depart + tof * u.s).to_datetime(timezone=UTC)
    return LambertPoint(
        tof_s=tof,
        arrival=arrival,
        delta_v_ms=transfer.delta_v_m_s,
        delta_v1_ms=transfer.delta_v1_m_s,
        delta_v2_ms=transfer.delta_v2_m_s,
        revolutions=transfer.arc.revolutions,
        branch=transfer.arc.branch,
        transfer_angle_deg=transfer.arc.transfer_angle_deg,
        min_altitude_km=transfer.min_altitude_m / 1e3,
        safe=transfer.safe,
    )


@router.get(
    "/satellites/{norad_id}/transfer",
    operation_id="satelliteTransfer",
    summary="Δv to reach another satellite, by Lambert's problem, over a range of flight times",
    response_model=LambertResponse,
)
def transfer(
    norad_id: NoradId,
    request: Request,
    conn: Database,
    to: Annotated[int, Query(ge=1, le=999_999_999, description="The target's NORAD number.")],
    depart: Annotated[datetime | None, Query(description="UTC (default: now).")] = None,
    tof_min_s: Annotated[float | None, Query(gt=0, le=MAX_TOF_S)] = None,
    tof_max_s: Annotated[float | None, Query(gt=0, le=MAX_TOF_S)] = None,
    steps: Annotated[int, Query(ge=2, le=240)] = 96,
) -> LambertResponse:
    if to == norad_id:
        raise problem(422, "same_satellite", "Choose another satellite to transfer to.")
    chaser_record, chaser_snap, chaser = _lookup(request, conn, norad_id, None)
    target_record, target_snap, target = _lookup(request, conn, to, None)
    # By default: a tenth of the faster orbit's period to two turns of the slower one.
    periods = [2 * math.pi / s.no_kozai * 60.0 for s in (chaser, target)]
    low = tof_min_s if tof_min_s is not None else min(periods) / 10.0
    high = tof_max_s if tof_max_s is not None else min(MAX_TOF_S, 2.0 * max(periods))
    if not high > low:
        raise problem(422, "empty_window", "The longest flight must be longer than the shortest.")
    start = Time([_time(depart).isot], scale="utc")
    tofs = np.linspace(low, high, steps)
    try:
        leave = propagate(chaser, start)
        meet = propagate(target, start[0] + tofs * u.s)
    except PropagationError as error:
        raise problem(422, "sgp4_error", f"SGP4 cannot reach these times: {error}") from error
    if not leave.ok[0]:
        raise problem(422, "sgp4_error", "SGP4 cannot place the departing satellite then.")
    r1, v1 = leave.r_km[0] * 1e3, leave.v_km_s[0] * 1e3
    points: list[LambertPoint] = []
    for k, tof in enumerate(tofs):
        if not meet.ok[k]:
            continue
        found = cheapest(r1, v1, meet.r_km[k] * 1e3, meet.v_km_s[k] * 1e3, float(tof))
        if found is not None:
            points.append(_point(found, float(tof), start[0]))
    safe = [p for p in points if p.safe]
    best = min(safe, key=lambda p: p.delta_v_ms) if safe else None
    return LambertResponse(
        from_element_set=_element_set(chaser_record, chaser_snap),
        to_element_set=_element_set(target_record, target_snap),
        depart=start[0].to_datetime(timezone=UTC),
        prograde=float(np.cross(r1, v1)[2]) >= 0.0,
        points=points,
        failed=steps - len(points),
        best=best,
        notes=[
            "Two-body arcs between SGP4 positions (Lambert's problem, Izzo's algorithm in "
            f"aerospace-mcp {version('aerospace-mcp')}): a first estimate of the Δv. J2 and "
            "drag bend a real arc over hours, which a real rendezvous corrects on the way.",
            f"Each flight time takes the cheapest arc of up to {MAX_REVOLUTIONS} whole turns "
            "about the Earth, in the departing satellite's direction of motion.",
            f"Arcs dipping below {MIN_ALTITUDE_M / 1e3:.0f} km would meet the atmosphere: they "
            "are listed but not chosen as the best.",
        ],
        model=_model(),
    )
