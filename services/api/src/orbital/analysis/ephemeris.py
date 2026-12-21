"""SGP4 states sampled for the browser, which interpolates between them.

The 3D view animates real satellites from these samples (cubic Hermite
interpolation of positions and their rates), so the browser needs no SGP4 of
its own. The step adapts to the orbit: a fiftieth of a turn at its fastest
angular rate (at perigee), so an eccentric orbit is sampled as densely near
perigee as a circular one everywhere, a little denser for high perigees,
between 30 s and 10 min.

The rates are the time derivative of SGP4's positions (central difference,
+-0.5 s), not SGP4's velocity output: that is not exactly the derivative of
its positions (a few cm/s in low orbit, up to about 15 m/s for deep-space
orbits, whose lunar-solar terms it leaves out of the velocity), and the
mismatch would cost Hermite interpolation hundreds of metres a quarter of
the way into an interval. Every ephemeris carries its measured
interpolation error: against SGP4 at three points in every interval, after
rounding to what the API serves (``tests/test_ephemeris.py``).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final

import numpy as np
from astropy import units as u
from astropy.time import Time
from numpy.typing import NDArray
from sgp4.api import Satrec

from orbital.analysis.propagation import propagate

MAX_HOURS: Final = 240.0
MAX_SAMPLES: Final = 20_000
#: Half the central-difference interval for the rates (s).
RATE_DT_S: Final = 0.5
#: A low orbit's radius, where a fiftieth of a turn per step interpolates to about 5 m (km).
REFERENCE_RADIUS_KM: Final = 6_800.0


class SampleLimitError(ValueError):
    """The window at this step needs more than MAX_SAMPLES states."""


def period_s(sat: Satrec) -> float:
    return float(2 * math.pi / sat.no_kozai * 60.0)  # no_kozai: rad/min


def default_step_s(sat: Satrec) -> float:
    """A fiftieth of a turn at the orbit's fastest angular rate (at perigee: the mean motion
    times sqrt(1 + e) / (1 - e)^1.5), shortened by (6,800 km / perigee radius)^(1/4) above a
    low orbit's radius, between 30 s and 10 min.

    At a fixed angle per step, the interpolation error grows with the distance from the
    Earth's centre (as r (omega h)^4); the fourth root keeps it near a low orbit's 5 m."""
    e = min(sat.ecco, 0.99)
    step = period_s(sat) / 50.0 * (1.0 - e) ** 1.5 / math.sqrt(1.0 + e)
    perigee_km = sat.a * sat.radiusearthkm * (1.0 - e)
    step *= min(1.0, (REFERENCE_RADIUS_KM / perigee_km) ** 0.25)
    return float(min(600.0, max(30.0, step)))


@dataclass(frozen=True)
class Ephemeris:
    start: Time  # the first sample's time (UTC)
    step_s: float
    t_s: NDArray[np.float64]  # seconds from ``start`` (SGP4 failures left out)
    r_km: NDArray[np.float64]  # TEME, rounded to metres
    v_km_s: NDArray[np.float64]  # d r/dt, rounded to mm/s
    #: Largest Hermite-versus-SGP4 distance found in the intervals (km).
    interpolation_error_km: float


def hermite(
    t0: NDArray[np.float64],
    r0: NDArray[np.float64],
    v0: NDArray[np.float64],
    t1: NDArray[np.float64],
    r1: NDArray[np.float64],
    v1: NDArray[np.float64],
    t: NDArray[np.float64],
) -> NDArray[np.float64]:
    """Cubic Hermite positions at times ``t``, one per interval (t0, t1)."""
    h = (t1 - t0)[:, None]
    s = ((t - t0)[:, None]) / h
    s2, s3 = s * s, s * s * s
    return np.asarray(
        (2 * s3 - 3 * s2 + 1) * r0
        + (s3 - 2 * s2 + s) * h * v0
        + (-2 * s3 + 3 * s2) * r1
        + (s3 - s2) * h * v1,
        dtype=np.float64,
    )


def _interpolation_error_km(
    sat: Satrec,
    first: Time,
    t_s: NDArray[np.float64],
    r: NDArray[np.float64],
    v: NDArray[np.float64],
    step: float,
) -> float:
    # Only whole intervals: SGP4 failures leave gaps the browser does not bridge.
    whole = np.flatnonzero(np.isclose(np.diff(t_s), step))
    if whole.size == 0:
        return 0.0
    worst = 0.0
    for fraction in (0.25, 0.5, 0.75):
        t = t_s[whole] + fraction * step
        truth = propagate(sat, first + t * u.s)
        guess = hermite(
            t_s[whole], r[whole], v[whole], t_s[whole + 1], r[whole + 1], v[whole + 1], t
        )
        ok = truth.ok
        worst = max(worst, float(np.max(np.linalg.norm(guess[ok] - truth.r_km[ok], axis=1))))
    return worst


def sample(
    sat: Satrec, start: Time, hours: float, step_s: float | None = None, pad: bool = False
) -> Ephemeris:
    """States every ``step_s`` from ``start`` through ``start + hours`` (the last one at or
    after the end); ``pad`` adds half a period each side, so an orbit can be drawn around any
    time in the window. The default step widens if the window would need more than MAX_SAMPLES
    states; a given step that would raises SampleLimitError."""
    span = hours * 3600.0
    first = start
    if pad:
        half = period_s(sat) / 2.0
        first = start - half * u.s
        span += 2 * half
    step = max(default_step_s(sat), span / (MAX_SAMPLES - 1)) if step_s is None else step_s
    # Whole milliseconds, as the API serves the times: a sample served 0.5 ms off its real
    # time would cost the browser up to 4 m in low orbit, unseen by the error measured here.
    step = round(step, 3)
    count = math.ceil(span / step - 1e-9) + 1
    if count > MAX_SAMPLES:
        raise SampleLimitError(
            f"{count} states at a {step:g} s step, more than {MAX_SAMPLES}: "
            "use a longer step or a shorter window"
        )
    offsets = np.arange(count, dtype=np.float64) * step
    states = propagate(sat, first + offsets * u.s)
    ahead = propagate(sat, first + (offsets + RATE_DT_S) * u.s)
    behind = propagate(sat, first + (offsets - RATE_DT_S) * u.s)
    ok = states.ok & ahead.ok & behind.ok
    t_s = offsets[ok]
    r = np.round(states.r_km[ok], 3)
    v = np.round((ahead.r_km[ok] - behind.r_km[ok]) / (2 * RATE_DT_S), 6)
    return Ephemeris(first, step, t_s, r, v, _interpolation_error_km(sat, first, t_s, r, v, step))
