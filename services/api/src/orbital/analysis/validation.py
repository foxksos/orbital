"""SGP4 against an independent ephemeris (NASA's ISS OEM), in RIC components.

At each of the ephemeris's times, the SGP4 state from a GP element set is
taken to GCRS and compared with the ephemeris state. The difference is
expressed in the ephemeris's own radial / in-track / cross-track frame:
radial along r, cross-track along the cross product of r and v, in-track completing
the triad.
EME2000 and GCRS differ by a frame bias of about 23 mas (under 1 m at the
ISS's distance), which this ignores.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from astropy.time import Time
from numpy.typing import NDArray
from sgp4.api import Satrec

from orbital.analysis import frames
from orbital.analysis.oem import INERTIAL_FRAMES, Oem, OemError
from orbital.analysis.propagation import epoch_age_days, propagate


@dataclass(frozen=True)
class Comparison:
    times: Time
    age_days: NDArray[np.float64]  # from the GP element set's epoch
    radial_km: NDArray[np.float64]
    in_track_km: NDArray[np.float64]
    cross_track_km: NDArray[np.float64]

    @property
    def distance_km(self) -> NDArray[np.float64]:
        return np.asarray(np.sqrt(self.radial_km**2 + self.in_track_km**2 + self.cross_track_km**2))

    def within(self, days: float) -> Comparison:
        """Only the times within ``days`` of the element set's epoch."""
        keep = np.abs(self.age_days) <= days
        return Comparison(
            self.times[keep],
            self.age_days[keep],
            self.radial_km[keep],
            self.in_track_km[keep],
            self.cross_track_km[keep],
        )


def ric(
    r_ref: NDArray[np.float64], v_ref: NDArray[np.float64], r: NDArray[np.float64]
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]]:
    """The components of ``r - r_ref`` along the reference's radial, in-track, cross-track axes."""
    radial = r_ref / np.linalg.norm(r_ref, axis=1, keepdims=True)
    h = np.cross(r_ref, v_ref)
    cross = h / np.linalg.norm(h, axis=1, keepdims=True)
    in_track = np.cross(cross, radial)
    d = r - r_ref
    return (
        np.einsum("ij,ij->i", d, radial),
        np.einsum("ij,ij->i", d, in_track),
        np.einsum("ij,ij->i", d, cross),
    )


def compare(sat: Satrec, oem: Oem) -> Comparison:
    """SGP4 minus the ephemeris at every ephemeris time SGP4 can reach."""
    times_parts, ages, rs, its, cs = [], [], [], [], []
    for segment in oem.segments:
        if segment.ref_frame not in INERTIAL_FRAMES:
            raise OemError(f"frame {segment.ref_frame!r}: ORBITAL compares in EME2000/GCRF only")
        states = propagate(sat, segment.times)
        ok = states.ok
        r_gcrs, _ = frames.gcrs(states.times[ok], states.r_km[ok], states.v_km_s[ok])
        radial, in_track, cross = ric(segment.r_km[ok], segment.v_km_s[ok], r_gcrs)
        times_parts.append(states.times[ok])
        ages.append(epoch_age_days(sat, states.times[ok]))
        rs.append(radial)
        its.append(in_track)
        cs.append(cross)
    times = Time(
        np.concatenate([t.jd1 for t in times_parts]),
        np.concatenate([t.jd2 for t in times_parts]),
        format="jd",
        scale="utc",
    )
    return Comparison(
        times, np.concatenate(ages), np.concatenate(rs), np.concatenate(its), np.concatenate(cs)
    )
