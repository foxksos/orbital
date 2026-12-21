"""Secular drift of an orbit under Earth's oblateness (J2), to first order.

Earth's equatorial bulge turns an orbit's plane and its ellipse slowly and
steadily (Vallado, *Fundamentals of Astrodynamics and Applications*, ch. 9;
Curtis, *Orbital Mechanics for Engineering Students*, §4.7):

    p = a (1 - e^2),  k = n J2 (R / p)^2
    dΩ/dt = -(3/2) k cos i                           (nodal regression)
    dω/dt = (3/4) k (5 cos^2 i - 1)                  (perigee rotation)
    dM/dt = n [1 + (3/4) J2 (R/p)^2 sqrt(1 - e^2) (3 cos^2 i - 1)]

The node stands still for a polar orbit; the perigee for the critical
inclinations, 63.43° and 116.57° (Molniya, Tundra). An orbit is
sun-synchronous when its node turns with the mean Sun, 360° a tropical
year: cos i = -(2/3) Ω̇☉ / k. These are rates of *mean* elements; the
osculating elements also oscillate about them, by up to some hundredths of
a degree in low orbit.

The units are SI (metres, seconds, radians); the constants are ORBITAL's
(constants.py). Higher zonals (J4: a few tenths of a percent in low orbit)
and the Sun and Moon (which dominate beyond geostationary distance) are left
out: tests/test_j2.py measures both against SGP4.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final

from orbital.core.constants import J2_EARTH, MU_EARTH_M3S2, R_EARTH_M

#: The mean Sun's motion: 360° in a tropical year (365.2422 days), rad/s.
SUN_RATE_RAD_S: Final = 2.0 * math.pi / (365.2421897 * 86_400.0)
#: Where the perigee stands still: cos^2 i = 1/5.
CRITICAL_INCLINATION_DEG: Final = math.degrees(math.acos(math.sqrt(0.2)))
#: Seconds in a day, for rates in degrees a day.
DAY_S: Final = 86_400.0
#: Slower than this (a turn in a million years), an element stands still.
STANDING_STILL_DEG_PER_DAY: Final = 1e-6


@dataclass(frozen=True)
class SecularRates:
    """First-order J2 rates of the mean elements, rad/s."""

    raan: float
    arg_perigee: float
    #: The mean anomaly's rate: the mean motion, corrected for J2.
    mean_anomaly: float
    #: Unperturbed mean motion sqrt(mu / a^3), for comparison.
    mean_motion: float


def _check(a_m: float, e: float) -> None:
    if not (a_m > 0 and math.isfinite(a_m)):
        raise ValueError(f"semi-major axis must be positive, not {a_m}")
    if not 0 <= e < 1:
        raise ValueError(f"eccentricity must be in [0, 1), not {e}")


def _k(a_m: float, e: float) -> tuple[float, float]:
    """(n, n J2 (R/p)^2)."""
    n = math.sqrt(MU_EARTH_M3S2 / a_m**3)
    p = a_m * (1.0 - e * e)
    return n, n * J2_EARTH * (R_EARTH_M / p) ** 2


def secular_rates(a_m: float, e: float, inclination_rad: float) -> SecularRates:
    """The J2 secular rates for mean elements a (m), e and i (rad)."""
    _check(a_m, e)
    n, k = _k(a_m, e)
    c = math.cos(inclination_rad)
    return SecularRates(
        raan=-1.5 * k * c,
        arg_perigee=0.75 * k * (5.0 * c * c - 1.0),
        mean_anomaly=n + 0.75 * k * math.sqrt(1.0 - e * e) * (3.0 * c * c - 1.0),
        mean_motion=n,
    )


def sun_synchronous_inclination(a_m: float, e: float) -> float | None:
    """The inclination (rad) whose nodal regression follows the mean Sun, or None when J2 is
    too weak at this size of orbit (beyond about 12,350 km for a circular one)."""
    _check(a_m, e)
    _, k = _k(a_m, e)
    cos_i = -(2.0 / 3.0) * SUN_RATE_RAD_S / k
    return math.acos(cos_i) if -1.0 <= cos_i <= 1.0 else None


def deg_per_day(rate_rad_s: float) -> float:
    return math.degrees(rate_rad_s) * DAY_S


def cycle_days(rate_rad_s: float) -> float | None:
    """Days for a full turn at this rate; None if it stands still, as a polar orbit's node
    does (cos 90° is 6e-17 in floating point, not 0, which would give ~1e17 days)."""
    if abs(deg_per_day(rate_rad_s)) < STANDING_STILL_DEG_PER_DAY:
        return None
    return 2.0 * math.pi / abs(rate_rad_s) / DAY_S
