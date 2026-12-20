"""Ground tracks, and passes of a satellite over a ground station.

Passes are found by sampling the satellite's elevation every ``step`` (a
fraction of its period, 10 s to 2 min), then refining each rise, set and
culmination on a one-second grid. Elevations are geometric (no refraction);
a pass whose peak lies between two samples by less than the step can be
missed only if it stays above the threshold for less than one step.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final

import numpy as np
from astropy import units as u
from astropy.time import Time
from numpy.typing import NDArray
from sgp4.api import Satrec

from orbital.analysis import frames
from orbital.analysis.propagation import propagate

MAX_PASS_DAYS: Final = 10.0
MAX_TRACK_MINUTES: Final = 3 * 1440


def sample_step_s(sat: Satrec) -> float:
    """About 1/150 of the period, between 10 s and 120 s."""
    period_s = 2 * np.pi / sat.no_kozai * 60.0  # no_kozai: rad/min
    return float(np.clip(period_s / 150.0, 10.0, 120.0))


@dataclass(frozen=True)
class TrackPoint:
    time: datetime
    lat_deg: float
    lon_deg: float
    height_km: float


def ground_track(sat: Satrec, start: Time, minutes: float, step_s: float) -> list[TrackPoint]:
    """Sub-satellite points from ``start`` for ``minutes`` (times SGP4 cannot reach left out)."""
    count = int(minutes * 60 // step_s) + 1
    times = start + np.arange(count) * step_s * u.s
    states = propagate(sat, times)
    ok = states.ok
    where = frames.geodetic(frames.itrs(states.times[ok], states.r_km[ok]))
    return [
        TrackPoint(t, float(lat), float(lon), float(h))
        for t, lat, lon, h in zip(
            states.times[ok].to_datetime(timezone=UTC),
            where.lat_deg,
            where.lon_deg,
            where.height_km,
            strict=True,
        )
    ]


@dataclass(frozen=True)
class Pass:
    rise: datetime | None  # None: already above the threshold when the window starts
    rise_azimuth_deg: float | None
    culmination: datetime
    max_elevation_deg: float
    culmination_azimuth_deg: float
    range_at_culmination_km: float
    set: datetime | None  # None: still above the threshold when the window ends
    set_azimuth_deg: float | None

    @property
    def duration_s(self) -> float | None:
        if self.rise is None or self.set is None:
            return None
        return (self.set - self.rise).total_seconds()


def _look(sat: Satrec, station: frames.Station, times: Time) -> tuple[Time, frames.Look]:
    states = propagate(sat, times)
    ok = states.ok
    return states.times[ok], frames.look_angles(
        station, frames.itrs(states.times[ok], states.r_km[ok])
    )


def _crossing(
    sat: Satrec, station: frames.Station, t0: Time, step_s: float, threshold: float
) -> tuple[datetime, float]:
    """The second at which the elevation crosses ``threshold`` within [t0, t0 + step]."""
    times, look = _look(sat, station, t0 + np.arange(0, step_s + 1.0, 1.0) * u.s)
    above = look.elevation_deg >= threshold
    flips = np.nonzero(above[1:] != above[:-1])[0]
    i = int(flips[0]) + 1 if flips.size else len(times) - 1
    return times[i].to_datetime(timezone=UTC), float(look.azimuth_deg[i])


def find_passes(
    sat: Satrec,
    station: frames.Station,
    start: Time,
    days: float,
    min_elevation_deg: float = 10.0,
) -> list[Pass]:
    """Every pass above ``min_elevation_deg`` from ``start`` for ``days``."""
    step = sample_step_s(sat)
    count = int(days * 86_400 // step) + 1
    times, look = _look(sat, station, start + np.arange(count) * step * u.s)
    if len(times) < 2:
        return []
    above: NDArray[np.bool_] = look.elevation_deg >= min_elevation_deg
    passes: list[Pass] = []
    i = 0
    n = len(times)
    while i < n:
        if not above[i]:
            i += 1
            continue
        first = i
        while i < n and above[i]:
            i += 1
        last = i - 1  # samples first..last are above the threshold
        rise = rise_az = None
        if first > 0:
            rise, rise_az = _crossing(sat, station, times[first - 1], step, min_elevation_deg)
        set_ = set_az = None
        if last < n - 1:
            set_, set_az = _crossing(sat, station, times[last], step, min_elevation_deg)
        # The culmination, to the second, around the highest sample.
        top = first + int(np.argmax(look.elevation_deg[first : last + 1]))
        fine_t, fine = _look(sat, station, times[top] + np.arange(-step, step + 1.0, 1.0) * u.s)
        k = int(np.argmax(fine.elevation_deg))
        passes.append(
            Pass(
                rise=rise,
                rise_azimuth_deg=rise_az,
                culmination=fine_t[k].to_datetime(timezone=UTC),
                max_elevation_deg=float(fine.elevation_deg[k]),
                culmination_azimuth_deg=float(fine.azimuth_deg[k]),
                range_at_culmination_km=float(fine.range_km[k]),
                set=set_,
                set_azimuth_deg=set_az,
            )
        )
    return passes
