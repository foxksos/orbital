"""Transfers between two catalog satellites, by Lambert's problem.

Given where the chaser is when it leaves (SGP4, TEME) and where the target
will be a time of flight later, Lambert's problem gives the two-body arc
between the two positions in exactly that time; the burns are the velocity
changes at either end. aerospace-mcp solves it natively with Izzo's
algorithm (D. Izzo, "Revisiting Lambert's problem", CMDA 2015), checked here
against textbook examples and against Kepler propagation of each arc
(tests/test_lambert.py).

The arc turns the way the chaser moves (a sun-synchronous orbit is
retrograde; a polar one turns neither way about the Earth's axis, so the
direction is taken from the chaser's angular momentum, not its z component),
and with enough time it may also go round the Earth a whole number of times
first: of the arcs that exist, the one needing the least
Δv is kept. The arcs are two-body: a first estimate of the Δv, which J2
and drag change over hours (as on a real rendezvous, which corrects its
course on the way). TEME is taken as inertial over the flight.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final, Literal

import numpy as np
from aerospace_mcp.integrations import orbits as aerospace_orbits
from numpy.typing import NDArray

from orbital.core.constants import MU_EARTH_M3S2, R_EARTH_M

#: Below this height an arc runs into the atmosphere (as the transfer planner's limit).
MIN_ALTITUDE_M: Final = 100e3
#: Whole revolutions tried before arrival, at most.
MAX_REVOLUTIONS: Final = 3

Branch = Literal["direct", "low", "high"]


class LambertError(ValueError):
    """No arc: the positions are collinear with the Earth's centre, or the solver failed."""


@dataclass(frozen=True)
class Arc:
    v1_m_s: NDArray[np.float64]  # on the arc, leaving r1
    v2_m_s: NDArray[np.float64]  # on the arc, arriving at r2
    transfer_angle_deg: float
    revolutions: int
    branch: Branch
    #: The lowest point along the arc, from the Earth's centre (m).
    min_radius_m: float


def _true_anomaly(
    r: NDArray[np.float64], v: NDArray[np.float64], e_vec: NDArray[np.float64]
) -> float:
    e = float(np.linalg.norm(e_vec))
    if e < 1e-12:
        return 0.0
    cos_nu = float(np.dot(e_vec, r) / (e * np.linalg.norm(r)))
    nu = math.acos(max(-1.0, min(1.0, cos_nu)))
    return nu if float(np.dot(r, v)) >= 0 else 2.0 * math.pi - nu


def min_radius_m(
    r1: NDArray[np.float64], v1: NDArray[np.float64], r2: NDArray[np.float64], revolutions: int
) -> float:
    """The lowest radius along the arc from r1 (velocity v1) to r2: its periapsis if the arc
    passes it, else the lower end."""
    mu = MU_EARTH_M3S2
    h = np.cross(r1, v1)
    e_vec = np.cross(v1, h) / mu - r1 / np.linalg.norm(r1)
    e = float(np.linalg.norm(e_vec))
    p = float(np.dot(h, h)) / mu
    periapsis = p / (1.0 + e)
    ends = min(float(np.linalg.norm(r1)), float(np.linalg.norm(r2)))
    if revolutions > 0:
        return periapsis
    # The arc's true anomaly runs from nu1 to nu2 in the direction of motion: it passes
    # the periapsis (0) if it wraps around (elliptic) or crosses zero (hyperbolic).
    if e < 1e-12:
        return ends  # a circle: every point is as low
    nu1 = _true_anomaly(r1, v1, e_vec)
    # r2's true anomaly: its angle from the eccentricity vector, the way the motion goes (h).
    along = float(np.dot(np.cross(e_vec, r2), h)) / float(np.linalg.norm(h))
    nu2 = math.atan2(along, float(np.dot(e_vec, r2))) % (2.0 * math.pi)
    if e < 1.0:
        passes = nu2 < nu1
    else:
        signed1 = nu1 - 2.0 * math.pi if nu1 > math.pi else nu1
        signed2 = nu2 - 2.0 * math.pi if nu2 > math.pi else nu2
        passes = signed1 < 0.0 <= signed2
    return periapsis if passes else ends


def solve(
    r1_m: NDArray[np.float64],
    r2_m: NDArray[np.float64],
    tof_s: float,
    prograde: bool,
    revolutions: int = 0,
    low_path: bool = True,
) -> Arc:
    """One Lambert arc (aerospace-mcp, Izzo's algorithm)."""
    try:
        answer = aerospace_orbits.solve_lambert(
            [float(x) for x in r1_m],
            [float(x) for x in r2_m],
            float(tof_s),
            mu=MU_EARTH_M3S2,
            prograde=prograde,
            revolutions=revolutions,
            low_path=low_path,
        )
    except (ValueError, RuntimeError) as error:
        raise LambertError(str(error)) from error
    v1 = np.asarray(answer["v1_ms"], dtype=np.float64)
    v2 = np.asarray(answer["v2_ms"], dtype=np.float64)
    branch: Branch = "direct" if revolutions == 0 else ("low" if low_path else "high")
    return Arc(
        v1_m_s=v1,
        v2_m_s=v2,
        transfer_angle_deg=float(answer["transfer_angle_deg"]),
        revolutions=revolutions,
        branch=branch,
        min_radius_m=min_radius_m(r1_m, v1, r2_m, revolutions),
    )


@dataclass(frozen=True)
class Transfer:
    arc: Arc
    delta_v1_m_s: float  # leaving the chaser's orbit
    delta_v2_m_s: float  # matching the target's velocity

    @property
    def delta_v_m_s(self) -> float:
        return self.delta_v1_m_s + self.delta_v2_m_s

    @property
    def min_altitude_m(self) -> float:
        return self.arc.min_radius_m - R_EARTH_M

    @property
    def safe(self) -> bool:
        return self.min_altitude_m >= MIN_ALTITUDE_M


def turns_with(
    r1_m: NDArray[np.float64], v1_m_s: NDArray[np.float64], r2_m: NDArray[np.float64]
) -> bool:
    """Izzo's ``prograde`` flag for an arc that turns the way the chaser moves.

    The flag fixes the arc's turn about +z: the short way from r1 to r2 when r1 x r2
    points up for ``prograde`` (down otherwise), else the long way. The chaser's own
    z component cannot choose it: near a polar orbit it is tiny, and a target in a
    slightly different plane would then get the arc that turns against the chaser."""
    normal = np.cross(r1_m, r2_m)
    short_way = float(np.dot(normal, np.cross(r1_m, v1_m_s))) > 0.0
    return (float(normal[2]) >= 0.0) == short_way


def cheapest(
    r1_m: NDArray[np.float64],
    v1_m_s: NDArray[np.float64],
    r2_m: NDArray[np.float64],
    v2_m_s: NDArray[np.float64],
    tof_s: float,
    max_revolutions: int = MAX_REVOLUTIONS,
) -> Transfer | None:
    """The transfer needing the least Δv in this time of flight, preferring arcs that stay
    above MIN_ALTITUDE_M; None if there is no arc at all."""
    prograde = turns_with(r1_m, v1_m_s, r2_m)
    found: list[Transfer] = []
    for revolutions in range(max_revolutions + 1):
        for low_path in (True,) if revolutions == 0 else (True, False):
            try:
                arc = solve(r1_m, r2_m, tof_s, prograde, revolutions, low_path)
            except LambertError:
                continue  # collinear, or too many revolutions for the time
            found.append(
                Transfer(
                    arc=arc,
                    delta_v1_m_s=float(np.linalg.norm(arc.v1_m_s - v1_m_s)),
                    delta_v2_m_s=float(np.linalg.norm(v2_m_s - arc.v2_m_s)),
                )
            )
    if not found:
        return None
    return min(found, key=lambda t: (not t.safe, t.delta_v_m_s))
