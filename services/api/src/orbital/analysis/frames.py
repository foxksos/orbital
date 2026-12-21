"""From SGP4's TEME to the Earth-fixed frame, the ground, a ground station and GCRS.

Astropy does the transformations:

- TEME → ITRS: the GMST (IAU 1982) rotation SGP4 is defined with, then polar
  motion (Vallado's method, as Astropy implements it);
- ITRS → GCRS: the IAU 2006/2000A precession-nutation, with UT1 and polar
  motion from IERS data;
- geodetic coordinates on the WGS-84 ellipsoid;
- a ground station's view: azimuth, elevation and range, computed
  geometrically in the station's local east-north-up frame (no atmospheric
  refraction, which lifts objects near the horizon by about 0.5°).

**Earth orientation data** (UT1 − UTC, polar motion) comes from the IERS
file that the ``astropy-iers-data`` package bundles, pinned in uv.lock; it
holds measurements and a year of predictions. Astropy's own background
downloads are switched off here: ORBITAL downloads only through
``orbital.ingest``, within each source's rules.
"""

from __future__ import annotations

from dataclasses import dataclass
from importlib.metadata import version
from typing import Final

import numpy as np
from astropy import units as u
from astropy.coordinates import (
    GCRS,
    ITRS,
    TEME,
    CartesianDifferential,
    CartesianRepresentation,
    EarthLocation,
)
from astropy.time import Time
from astropy.utils import iers
from astropy_iers_data import IERS_A_FILE
from numpy.typing import NDArray

iers.conf.auto_download = False  # no network from Astropy: see the module docstring
iers.conf.iers_degraded_accuracy = "warn"  # past the predictions: warn, do not fail
_EOP_TABLE: Final = iers.IERS_A.open(IERS_A_FILE)
iers.earth_orientation_table.set(_EOP_TABLE)

EOP_DATA: Final = (
    f"IERS finals2000A (measured, then predicted) from astropy-iers-data "
    f"{version('astropy-iers-data')}, covering until MJD {float(_EOP_TABLE['MJD'][-1].value):.0f}"
)
FRAMES: Final = (
    f"TEME → ITRS by GMST (IAU 1982) and polar motion; ITRS → GCRS by IAU 2006/2000A "
    f"(Astropy {version('astropy')}); WGS-84 geodetic coordinates"
)
EOP_LAST_MJD: Final = float(_EOP_TABLE["MJD"][-1].value)


def gmst_deg(times: Time) -> NDArray[np.float64]:
    """Greenwich mean sidereal time (IAU 1982, from UT1): the angle TEME turns by to the Earth."""
    return np.asarray(times.sidereal_time("mean", "greenwich", model="IAU1982").deg, dtype=float)


def itrs(times: Time, r_teme_km: NDArray[np.float64]) -> NDArray[np.float64]:
    """Earth-fixed (ITRS) positions in km."""
    teme = TEME(CartesianRepresentation(r_teme_km.T * u.km), obstime=times)
    fixed = teme.transform_to(ITRS(obstime=times))
    return np.asarray(fixed.cartesian.xyz.to_value(u.km).T, dtype=float)


def gcrs(
    times: Time, r_teme_km: NDArray[np.float64], v_teme_km_s: NDArray[np.float64]
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Positions (km) and velocities (km/s) in GCRS (the J2000/EME2000 axes to ~20 mas)."""
    rep = CartesianRepresentation(r_teme_km.T * u.km).with_differentials(
        CartesianDifferential(v_teme_km_s.T * u.km / u.s)
    )
    inertial = TEME(rep, obstime=times).transform_to(GCRS(obstime=times))
    r = np.asarray(inertial.cartesian.xyz.to_value(u.km).T, dtype=float)
    v = np.asarray(inertial.velocity.d_xyz.to_value(u.km / u.s).T, dtype=float)
    return r, v


@dataclass(frozen=True)
class Geodetic:
    lat_deg: NDArray[np.float64]
    lon_deg: NDArray[np.float64]  # -180 to 180, east positive
    height_km: NDArray[np.float64]  # above the WGS-84 ellipsoid


def geodetic(r_itrs_km: NDArray[np.float64]) -> Geodetic:
    location = EarthLocation.from_geocentric(*(r_itrs_km.T * u.km))
    lon, lat, height = location.to_geodetic("WGS84")
    return Geodetic(
        lat_deg=np.asarray(lat.to_value(u.deg), dtype=float),
        lon_deg=np.asarray(((lon.to_value(u.deg) + 180.0) % 360.0) - 180.0, dtype=float),
        height_km=np.asarray(height.to_value(u.km), dtype=float),
    )


@dataclass(frozen=True)
class Station:
    lat_deg: float
    lon_deg: float
    height_m: float = 0.0

    def ecef_km(self) -> NDArray[np.float64]:
        loc = EarthLocation.from_geodetic(
            self.lon_deg * u.deg, self.lat_deg * u.deg, self.height_m * u.m, ellipsoid="WGS84"
        )
        return np.array([c.to_value(u.km) for c in (loc.x, loc.y, loc.z)], dtype=float)

    def enu_rotation(self) -> NDArray[np.float64]:
        """Rows: the local east, north and up unit vectors in ITRS (geodetic up)."""
        lat, lon = np.radians(self.lat_deg), np.radians(self.lon_deg)
        return np.array(
            [
                [-np.sin(lon), np.cos(lon), 0.0],
                [-np.sin(lat) * np.cos(lon), -np.sin(lat) * np.sin(lon), np.cos(lat)],
                [np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)],
            ]
        )


@dataclass(frozen=True)
class Look:
    azimuth_deg: NDArray[np.float64]  # from north, through east
    elevation_deg: NDArray[np.float64]  # geometric, no refraction
    range_km: NDArray[np.float64]


def look_angles(station: Station, r_itrs_km: NDArray[np.float64]) -> Look:
    """Where a ground station sees each position."""
    enu = (r_itrs_km - station.ecef_km()) @ station.enu_rotation().T
    east, north, up = enu[:, 0], enu[:, 1], enu[:, 2]
    rng = np.linalg.norm(enu, axis=1)
    return Look(
        azimuth_deg=np.degrees(np.arctan2(east, north)) % 360.0,
        elevation_deg=np.degrees(np.arcsin(np.clip(up / rng, -1.0, 1.0))),
        range_km=rng,
    )
