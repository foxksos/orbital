"""Derive ORBITAL's golden test vectors from textbook closed forms.

This script is deliberately independent of aerospace-mcp and of ORBITAL's own
code: it uses only the Python standard library and the equations written
below, so tests that compare an implementation against ``transfers.json``
compare it against an independent derivation (docs/SCIENCE.md §4).

Run from the repository root:

    python3 packages/golden/derive.py

It rewrites ``packages/golden/transfers.json`` (maneuvers) and
``packages/golden/propagation.json`` (Kepler motion over time and Earth's
sidereal angle). Review the diff: a changed value means a changed equation
or constant, never a formatting detail.
"""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# Constants, matching docs/SCIENCE.md §1 (and aerospace-mcp's sourced values).
MU_EARTH = 3.986004418e14  # m^3 s^-2, IERS Conventions 2010
R_EARTH = 6_378_137.0  # m, WGS-84 equatorial radius
J2_EARTH = 1.08262668e-3  # EGM-96 / JGM-3
EARTH_SOI_M = 924_500e3  # m, Laplace sphere of influence (rounded), docs/SCIENCE.md §1
GEO_RADIUS_M = 42_164e3  # m
LUNAR_DISTANCE_M = 384_400e3  # m, mean Earth-Moon distance

CLOSED_FORM_ABS_TOL = 1e-6  # m/s and s: two closed forms of the same equation


def circular_speed(r: float) -> float:
    return math.sqrt(MU_EARTH / r)


def vis_viva(r: float, a: float) -> float:
    """Speed at radius r on a conic of semi-major axis a: v^2 = mu (2/r - 1/a)."""
    return math.sqrt(MU_EARTH * (2.0 / r - 1.0 / a))


def half_period(a: float) -> float:
    return math.pi * math.sqrt(a**3 / MU_EARTH)


def hohmann(r1: float, r2: float) -> dict[str, float]:
    a_t = (r1 + r2) / 2.0
    dv1 = abs(vis_viva(r1, a_t) - circular_speed(r1))
    dv2 = abs(circular_speed(r2) - vis_viva(r2, a_t))
    return {
        "delta_v1_ms": dv1,
        "delta_v2_ms": dv2,
        "delta_v_total_ms": dv1 + dv2,
        "tof_s": half_period(a_t),
    }


def rotated_velocity_change(v_from: float, v_to: float, angle_deg: float) -> float:
    """|Δv| between velocities of speeds v_from and v_to separated by an angle."""
    angle = math.radians(angle_deg)
    return math.sqrt(v_from**2 + v_to**2 - 2.0 * v_from * v_to * math.cos(angle))


def bi_elliptic(r1: float, r2: float, rb: float, di_deg: float = 0.0) -> dict[str, float]:
    """Up to rb on one half-ellipse, down to r2 on another; any plane change at rb."""
    a1, a2 = (r1 + rb) / 2.0, (r2 + rb) / 2.0
    dv1 = abs(vis_viva(r1, a1) - circular_speed(r1))
    dv2 = rotated_velocity_change(vis_viva(rb, a1), vis_viva(rb, a2), di_deg)
    dv3 = abs(vis_viva(r2, a2) - circular_speed(r2))
    return {
        "delta_v1_ms": dv1,
        "delta_v2_ms": dv2,
        "delta_v3_ms": dv3,
        "delta_v_total_ms": dv1 + dv2 + dv3,
        "tof_s": half_period(a1) + half_period(a2),
    }


def hohmann_with_plane_change(
    r1: float, r2: float, di_deg: float, strategy: str
) -> dict[str, float]:
    """Hohmann r1 -> r2 plus an inclination change where the orbit is slowest.

    Burns are listed in time order. ``separate``: the plane change is its own
    burn on the larger circle (after arrival when climbing, before departure
    when descending): dv = 2 v sin(di/2). ``combined_at_apoapsis``: the plane
    change merges with the burn at the larger radius (law of cosines).
    """
    a_t = (r1 + r2) / 2.0
    vt1, vt2 = vis_viva(r1, a_t), vis_viva(r2, a_t)
    v1, v2 = circular_speed(r1), circular_speed(r2)
    climbing = r2 > r1
    if strategy == "separate":
        plane = 2.0 * (v2 if climbing else v1) * math.sin(math.radians(di_deg) / 2.0)
        departure, arrival = abs(vt1 - v1), abs(v2 - vt2)
        burns = [departure, arrival, plane] if climbing else [plane, departure, arrival]
    elif strategy == "combined_at_apoapsis":
        if climbing:
            burns = [abs(vt1 - v1), rotated_velocity_change(vt2, v2, di_deg)]
        else:
            burns = [rotated_velocity_change(v1, vt1, di_deg), abs(v2 - vt2)]
    else:
        raise ValueError(f"unknown strategy {strategy!r}")
    result = {f"delta_v{n}_ms": dv for n, dv in enumerate(burns, start=1)}
    result["delta_v_total_ms"] = math.fsum(burns)
    result["tof_s"] = half_period(a_t)
    return result


def pure_plane_change(r: float, di_deg: float) -> dict[str, float]:
    dv = 2.0 * circular_speed(r) * math.sin(math.radians(di_deg) / 2.0)
    return {"delta_v1_ms": dv, "delta_v_total_ms": dv, "tof_s": 0.0}


def orbit_period(a: float) -> float:
    return 2.0 * math.pi * math.sqrt(a**3 / MU_EARTH)


def j2_secular_raan_change_deg(a: float, e: float, i_deg: float, duration_s: float) -> float:
    """dΩ/dt = -(3/2) n J2 (R/p)^2 cos i, integrated over the duration."""
    n = math.sqrt(MU_EARTH / a**3)
    p = a * (1.0 - e**2)
    rate = -1.5 * n * J2_EARTH * (R_EARTH / p) ** 2 * math.cos(math.radians(i_deg))
    return math.degrees(rate * duration_s)


TROPICAL_YEAR_S = 365.2421897 * 86_400.0  # the mean Sun's period
DAY_S = 86_400.0


def j2_secular_rates_deg_per_day(a: float, e: float, i_deg: float) -> dict[str, float]:
    """First-order J2 rates of the node and the perigee (Vallado ch. 9; Curtis §4.7):
    dΩ/dt = -(3/2) n J2 (R/p)^2 cos i, dω/dt = (3/4) n J2 (R/p)^2 (5 cos^2 i - 1)."""
    n = math.sqrt(MU_EARTH / a**3)
    p = a * (1.0 - e**2)
    factor = n * J2_EARTH * (R_EARTH / p) ** 2
    cos_i = math.cos(math.radians(i_deg))
    return {
        "raan_rate_deg_per_day": math.degrees(-1.5 * factor * cos_i) * DAY_S,
        "arg_perigee_rate_deg_per_day": math.degrees(0.75 * factor * (5.0 * cos_i**2 - 1.0))
        * DAY_S,
    }


def sun_synchronous_inclination_deg(a: float, e: float) -> float:
    """The inclination at which dΩ/dt is the mean Sun's 360° per tropical year."""
    n = math.sqrt(MU_EARTH / a**3)
    p = a * (1.0 - e**2)
    cos_i = -(2.0 * math.pi / TROPICAL_YEAR_S) / (1.5 * n * J2_EARTH * (R_EARTH / p) ** 2)
    return math.degrees(math.acos(cos_i))


G0 = 9.80665  # m/s^2, standard gravity (exact, CGPM 1901)


def rocket_equation_budget(
    delta_vs: list[float], mass_kg: float, isp_s: float, mass_is: str
) -> dict[str, float]:
    """Tsiolkovsky, burn after burn: m_after = m_before exp(-dv / (Isp g0)). With ``final``
    the mass after the last burn is given and the starting mass follows from the total."""
    ve = isp_s * G0
    start = mass_kg if mass_is == "start" else mass_kg * math.exp(sum(delta_vs) / ve)
    out: dict[str, float] = {"start_mass_kg": start}
    mass = start
    for k, dv in enumerate(delta_vs, start=1):
        after = mass * math.exp(-dv / ve)
        out[f"burn{k}_propellant_kg"] = mass - after
        mass = after
    out["final_mass_kg"] = mass
    out["propellant_kg"] = start - mass
    return out


def case(
    case_id: str,
    kind: str,
    description: str,
    inputs: dict[str, Any],
    *,
    expected: dict[str, float] | None = None,
    expected_error: str | None = None,
    tolerance: dict[str, float] | None = None,
    implemented_by: str,
    source: str,
) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "id": case_id,
        "kind": kind,
        "description": description,
        "inputs": inputs,
        "implemented_by": implemented_by,
        "source": source,
    }
    if expected is not None:
        entry["expected"] = expected
        entry["tolerance"] = tolerance or {"abs": CLOSED_FORM_ABS_TOL}
    if expected_error is not None:
        entry["expected_error"] = expected_error
    return entry


def build() -> dict[str, Any]:
    leo300 = R_EARTH + 300e3
    iss_a = R_EARTH + 420e3
    j2_case = {
        "semi_major_axis_m": iss_a,
        "eccentricity": 0.0005,
        "inclination_deg": 51.64,
        "duration_s": 86_400.0,
        "time_step_s": 30.0,
    }
    cases = [
        case(
            "hohmann-leo300-geo",
            "hohmann",
            "Hohmann transfer, 300 km circular orbit to GEO radius",
            {"r1_m": leo300, "r2_m": GEO_RADIUS_M},
            expected=hohmann(leo300, GEO_RADIUS_M),
            implemented_by="aerospace-mcp",
            source="vis-viva closed form",
        ),
        case(
            "hohmann-420km-800km",
            "hohmann",
            "Hohmann transfer, 420 km to 800 km circular orbits",
            {"r1_m": R_EARTH + 420e3, "r2_m": R_EARTH + 800e3},
            expected=hohmann(R_EARTH + 420e3, R_EARTH + 800e3),
            implemented_by="aerospace-mcp",
            source="vis-viva closed form",
        ),
        case(
            "hohmann-leo300-lunar-distance",
            "hohmann",
            "Hohmann to lunar distance: Earth-centered two-body ellipse (Moon ignored)",
            {"r1_m": leo300, "r2_m": LUNAR_DISTANCE_M},
            expected=hohmann(leo300, LUNAR_DISTANCE_M),
            implemented_by="aerospace-mcp",
            source="vis-viva closed form",
        ),
        case(
            "bi-elliptic-leo300-lunar-rb2",
            "bi_elliptic",
            "Bi-elliptic transfer to lunar distance with r_b = 2 r2 (inside Earth's SOI)",
            {"r1_m": leo300, "r2_m": LUNAR_DISTANCE_M, "rb_m": 2 * LUNAR_DISTANCE_M},
            expected=bi_elliptic(leo300, LUNAR_DISTANCE_M, 2 * LUNAR_DISTANCE_M),
            implemented_by="orbital-core",
            source="vis-viva closed form",
        ),
        case(
            "bi-elliptic-leo300-lunar-rb5-outside-soi",
            "bi_elliptic",
            "Bi-elliptic with r_b = 5 r2 = 1,922,000 km: beyond Earth's SOI, must be rejected",
            {"r1_m": leo300, "r2_m": LUNAR_DISTANCE_M, "rb_m": 5 * LUNAR_DISTANCE_M},
            expected_error="outside_earth_soi",
            implemented_by="orbital-core",
            source="validity guard, docs/SCIENCE.md §3",
        ),
        case(
            "plane-change-leo300-i28.5-geo-separate",
            "plane_change",
            "300 km at i = 28.5° to equatorial GEO: Hohmann, then a separate plane change",
            {
                "r1_m": leo300,
                "r2_m": GEO_RADIUS_M,
                "inclination_change_deg": 28.5,
                "strategy": "separate",
            },
            expected=hohmann_with_plane_change(leo300, GEO_RADIUS_M, 28.5, "separate"),
            implemented_by="orbital-core",
            source="vis-viva + velocity rotation closed form",
        ),
        case(
            "plane-change-leo300-i28.5-geo-combined",
            "plane_change",
            "300 km at i = 28.5° to equatorial GEO: plane change combined with the apoapsis burn",
            {
                "r1_m": leo300,
                "r2_m": GEO_RADIUS_M,
                "inclination_change_deg": 28.5,
                "strategy": "combined_at_apoapsis",
            },
            expected=hohmann_with_plane_change(leo300, GEO_RADIUS_M, 28.5, "combined_at_apoapsis"),
            implemented_by="orbital-core",
            source="vis-viva + law of cosines closed form",
        ),
        case(
            "hohmann-geo-leo300-descending",
            "hohmann",
            "Hohmann transfer down from GEO radius to a 300 km circular orbit",
            {"r1_m": GEO_RADIUS_M, "r2_m": leo300},
            expected=hohmann(GEO_RADIUS_M, leo300),
            implemented_by="aerospace-mcp",
            source="vis-viva closed form",
        ),
        case(
            "hohmann-below-minimum-altitude",
            "hohmann",
            "Departure orbit at 90 km altitude: must be rejected",
            {"r1_m": R_EARTH + 90e3, "r2_m": GEO_RADIUS_M},
            expected_error="below_minimum_altitude",
            implemented_by="orbital-core",
            source="validity guard, docs/SCIENCE.md §3",
        ),
        case(
            "plane-change-geo-leo300-i28.5-combined-descending",
            "plane_change",
            "Equatorial GEO down to 300 km at i = 28.5°: plane change combined with the "
            "departure burn (the transfer's apoapsis)",
            {
                "r1_m": GEO_RADIUS_M,
                "r2_m": leo300,
                "inclination_change_deg": 28.5,
                "strategy": "combined_at_apoapsis",
            },
            expected=hohmann_with_plane_change(GEO_RADIUS_M, leo300, 28.5, "combined_at_apoapsis"),
            implemented_by="orbital-core",
            source="vis-viva + law of cosines closed form",
        ),
        case(
            "plane-change-geo-leo300-i28.5-separate-descending",
            "plane_change",
            "Equatorial GEO down to 300 km at i = 28.5°: separate plane change at GEO first",
            {
                "r1_m": GEO_RADIUS_M,
                "r2_m": leo300,
                "inclination_change_deg": 28.5,
                "strategy": "separate",
            },
            expected=hohmann_with_plane_change(GEO_RADIUS_M, leo300, 28.5, "separate"),
            implemented_by="orbital-core",
            source="vis-viva + velocity rotation closed form",
        ),
        case(
            "plane-change-pure-leo300-i28.5",
            "plane_change",
            "Pure plane change of 28.5° on a 300 km circular orbit",
            {
                "r1_m": leo300,
                "r2_m": leo300,
                "inclination_change_deg": 28.5,
                "strategy": "combined_at_apoapsis",
            },
            expected=pure_plane_change(leo300, 28.5),
            implemented_by="orbital-core",
            source="velocity rotation: dv = 2 v sin(di/2)",
        ),
        case(
            "bi-elliptic-leo300-i28.5-geo-rb100000km",
            "bi_elliptic",
            "300 km at i = 28.5° to equatorial GEO through r_b = 100,000 km, plane change at r_b",
            {
                "r1_m": leo300,
                "r2_m": GEO_RADIUS_M,
                "rb_m": 100_000e3,
                "inclination_change_deg": 28.5,
            },
            expected=bi_elliptic(leo300, GEO_RADIUS_M, 100_000e3, 28.5),
            implemented_by="orbital-core",
            source="vis-viva + law of cosines closed form",
        ),
        case(
            "period-iss-like",
            "orbit_period",
            "Period of an ISS-like orbit (a = R_E + 420 km, e = 0.0005)",
            {"semi_major_axis_m": iss_a, "eccentricity": 0.0005},
            expected={"period_s": orbit_period(iss_a)},
            implemented_by="aerospace-mcp",
            source="Kepler's third law",
        ),
        case(
            "j2-raan-drift-iss-like-1day",
            "j2_raan_drift",
            "RAAN change over one day under J2 (ISS-like orbit), propagated vs secular theory",
            j2_case,
            expected={
                "raan_change_deg": j2_secular_raan_change_deg(
                    iss_a, 0.0005, 51.64, j2_case["duration_s"]
                )
            },
            # Osculating (propagated) vs mean (secular) elements differ by ~0.3%.
            tolerance={"rel": 0.01},
            implemented_by="aerospace-mcp",
            source="secular J2 nodal regression (Vallado ch. 9)",
        ),
        case(
            "j2-secular-iss-like",
            "j2_secular",
            "Nodal regression and perigee rotation of an ISS-like orbit under J2",
            {"semi_major_axis_m": iss_a, "eccentricity": 0.0005, "inclination_deg": 51.64},
            expected=j2_secular_rates_deg_per_day(iss_a, 0.0005, 51.64),
            tolerance={"rel": 1e-9},
            implemented_by="orbital-core",
            source="first-order J2 secular rates (Vallado ch. 9; Curtis §4.7)",
        ),
        case(
            "j2-secular-gps-like",
            "j2_secular",
            "A GPS-like orbit (26,560 km, i = 55°): J2 is weak this high",
            {"semi_major_axis_m": 26_560e3, "eccentricity": 0.0, "inclination_deg": 55.0},
            expected=j2_secular_rates_deg_per_day(26_560e3, 0.0, 55.0),
            tolerance={"rel": 1e-9},
            implemented_by="orbital-core",
            source="first-order J2 secular rates (Vallado ch. 9; Curtis §4.7)",
        ),
        case(
            "j2-secular-molniya-critical",
            "j2_secular",
            "A Molniya orbit at the critical inclination: the perigee stands still",
            {
                "semi_major_axis_m": 26_600e3,
                "eccentricity": 0.74,
                "inclination_deg": math.degrees(math.acos(math.sqrt(0.2))),
            },
            expected=j2_secular_rates_deg_per_day(
                26_600e3, 0.74, math.degrees(math.acos(math.sqrt(0.2)))
            ),
            # The perigee rate is zero: an absolute tolerance, in degrees a day.
            tolerance={"abs": 1e-9},
            implemented_by="orbital-core",
            source="critical inclination, cos^2 i = 1/5 (Vallado ch. 9)",
        ),
        case(
            "j2-secular-retrograde",
            "j2_secular",
            "A retrograde orbit (700 km, i = 120°): the node advances",
            {"semi_major_axis_m": R_EARTH + 700e3, "eccentricity": 0.001, "inclination_deg": 120.0},
            expected=j2_secular_rates_deg_per_day(R_EARTH + 700e3, 0.001, 120.0),
            tolerance={"rel": 1e-9},
            implemented_by="orbital-core",
            source="first-order J2 secular rates (Vallado ch. 9; Curtis §4.7)",
        ),
        case(
            "rocket-equation-hohmann-leo-geo",
            "rocket_equation",
            "Propellant for the Hohmann transfer from 300 km to GEO, 1,000 kg delivered, Isp 320 s",
            {
                "delta_vs_ms": [
                    hohmann(leo300, GEO_RADIUS_M)["delta_v1_ms"],
                    hohmann(leo300, GEO_RADIUS_M)["delta_v2_ms"],
                ],
                "mass_kg": 1_000.0,
                "mass_is": "final",
                "isp_s": 320.0,
            },
            expected=rocket_equation_budget(
                [
                    hohmann(leo300, GEO_RADIUS_M)["delta_v1_ms"],
                    hohmann(leo300, GEO_RADIUS_M)["delta_v2_ms"],
                ],
                1_000.0,
                320.0,
                "final",
            ),
            tolerance={"rel": 1e-9},
            implemented_by="orbital-core",
            source="Tsiolkovsky's rocket equation, burn after burn (Curtis ch. 11)",
        ),
        case(
            "rocket-equation-from-start-mass",
            "rocket_equation",
            "Three burns from a 2,000-kg start with a 220-s monopropellant thruster",
            {
                "delta_vs_ms": [150.0, 0.0, 420.0],
                "mass_kg": 2_000.0,
                "mass_is": "start",
                "isp_s": 220.0,
            },
            expected=rocket_equation_budget([150.0, 0.0, 420.0], 2_000.0, 220.0, "start"),
            tolerance={"rel": 1e-9},
            implemented_by="orbital-core",
            source="Tsiolkovsky's rocket equation, burn after burn (Curtis ch. 11)",
        ),
        case(
            "j2-sun-synchronous-800km",
            "j2_secular",
            "The sun-synchronous inclination of an 800-km circular orbit (about 98.6°)",
            {"semi_major_axis_m": R_EARTH + 800e3, "eccentricity": 0.0},
            expected={
                "sun_synchronous_inclination_deg": sun_synchronous_inclination_deg(
                    R_EARTH + 800e3, 0.0
                )
            },
            tolerance={"rel": 1e-9},
            implemented_by="orbital-core",
            source="dΩ/dt = 360° per tropical year (Vallado ch. 9)",
        ),
    ]
    return {
        "schema_version": 1,
        "description": (
            "Golden test vectors for ORBITAL, derived by packages/golden/derive.py from "
            "closed forms independent of the implementations under test. See docs/SCIENCE.md §4."
        ),
        "constants": {
            "mu_earth_m3s2": MU_EARTH,
            "r_earth_m": R_EARTH,
            "j2_earth": J2_EARTH,
            "earth_soi_m": EARTH_SOI_M,
        },
        "cases": cases,
    }


# ---------------------------------------------------------------- propagation

J2000 = datetime(2000, 1, 1, 12, 0, 0, tzinfo=UTC)
#: Published check value: Vallado, "Fundamentals of Astrodynamics and
#: Applications", Example 3-5 (1992-08-20 12:14:00 UT1).
VALLADO_EX_3_5_GMST_DEG = 152.578787810


def solve_kepler(mean_anomaly: float, e: float) -> float:
    """Eccentric anomaly E from M = E - e sin E (Newton's method)."""
    m = math.remainder(mean_anomaly, 2.0 * math.pi)
    eccentric = m + 0.85 * e * math.copysign(1.0, math.sin(m)) if e > 0 else m
    for _ in range(50):
        step = (eccentric - e * math.sin(eccentric) - m) / (1.0 - e * math.cos(eccentric))
        eccentric -= step
        if abs(step) < 1e-15:
            break
    return eccentric + (mean_anomaly - m)


def kepler_state(elements: dict[str, float], t_s: float) -> tuple[list[float], list[float]]:
    """ECI position (m) and velocity (m/s) at t_s after the epoch, two-body."""
    a, e = elements["semi_major_axis_m"], elements["eccentricity"]
    inc = math.radians(elements["inclination_deg"])
    raan = math.radians(elements["raan_deg"])
    argp = math.radians(elements["arg_periapsis_deg"])
    n = math.sqrt(MU_EARTH / a**3)
    eccentric = solve_kepler(math.radians(elements["mean_anomaly_at_epoch_deg"]) + n * t_s, e)
    cos_e, sin_e = math.cos(eccentric), math.sin(eccentric)
    root = math.sqrt(1.0 - e * e)
    # Perifocal position and velocity, written in eccentric anomaly.
    x, y = a * (cos_e - e), a * root * sin_e
    e_dot = n / (1.0 - e * cos_e)
    vx, vy = -a * sin_e * e_dot, a * root * cos_e * e_dot
    co, so = math.cos(raan), math.sin(raan)
    cw, sw = math.cos(argp), math.sin(argp)
    ci, si = math.cos(inc), math.sin(inc)
    p_axis = (co * cw - so * sw * ci, so * cw + co * sw * ci, sw * si)
    q_axis = (-co * sw - so * cw * ci, -so * sw + co * cw * ci, cw * si)
    position = [x * p_axis[k] + y * q_axis[k] for k in range(3)]
    velocity = [vx * p_axis[k] + vy * q_axis[k] for k in range(3)]
    return position, velocity


def gmst_deg(utc_iso: str) -> float:
    """Greenwich mean sidereal time, IAU-1982 (Vallado eq. 3-47), UT1 taken as UTC."""
    moment = datetime.fromisoformat(utc_iso.replace("Z", "+00:00"))
    centuries = (moment - J2000).total_seconds() / 86_400.0 / 36_525.0
    seconds = (
        67_310.54841
        + (876_600.0 * 3_600.0 + 8_640_184.812866) * centuries
        + 0.093104 * centuries**2
        - 6.2e-6 * centuries**3
    )
    return (seconds / 240.0) % 360.0


PROPAGATION_FRACTIONS = (0.0, 0.13, 0.5, 0.999, 1.0, 2.37, 3.5, 5.01, 7.77, 9.25, 10.0)


def propagation_case(case_id: str, description: str, elements: dict[str, float]) -> dict[str, Any]:
    period = orbit_period(elements["semi_major_axis_m"])
    samples = []
    for fraction in PROPAGATION_FRACTIONS:
        t_s = fraction * period
        position, velocity = kepler_state(elements, t_s)
        samples.append({"t_s": t_s, "position_m": position, "velocity_ms": velocity})
    return {
        "id": case_id,
        "description": description,
        "elements": elements,
        "period_s": period,
        "tolerance": {"position_m": 1e-3, "velocity_ms": 1e-6},
        "samples": samples,
    }


def build_propagation() -> dict[str, Any]:
    vallado = gmst_deg("1992-08-20T12:14:00Z")
    if abs(vallado - VALLADO_EX_3_5_GMST_DEG) > 1e-6:
        raise AssertionError(f"GMST formula off: {vallado} vs {VALLADO_EX_3_5_GMST_DEG}")
    kepler = [
        propagation_case(
            "iss-like",
            "ISS-like orbit (420 km, nearly circular), 10 revolutions",
            {
                "semi_major_axis_m": R_EARTH + 420e3,
                "eccentricity": 0.0005,
                "inclination_deg": 51.64,
                "raan_deg": 30.0,
                "arg_periapsis_deg": 60.0,
                "mean_anomaly_at_epoch_deg": 10.0,
            },
        ),
        propagation_case(
            "geo",
            "Geostationary orbit, 10 revolutions",
            {
                "semi_major_axis_m": GEO_RADIUS_M,
                "eccentricity": 0.0,
                "inclination_deg": 0.0,
                "raan_deg": 0.0,
                "arg_periapsis_deg": 0.0,
                "mean_anomaly_at_epoch_deg": 75.0,
            },
        ),
        propagation_case(
            "molniya",
            "Molniya orbit (e = 0.74, i = 63.4°, ω = 270°), 10 revolutions",
            {
                "semi_major_axis_m": 26_600e3,
                "eccentricity": 0.74,
                "inclination_deg": 63.4,
                "raan_deg": 100.0,
                "arg_periapsis_deg": 270.0,
                "mean_anomaly_at_epoch_deg": 0.0,
            },
        ),
    ]
    gmst_epochs = [
        ("j2000", "2000-01-01T12:00:00Z", "J2000.0 epoch: 280.46061837° by definition"),
        ("vallado-3-5", "1992-08-20T12:14:00Z", "Vallado Example 3-5: 152.578787810°"),
        ("2026-solstice", "2026-12-21T20:50:00Z", "December 2026 solstice (approximate time)"),
        ("2010-midyear", "2010-06-21T18:30:00Z", "Mid-2010"),
        (
            "2049-end",
            "2049-12-31T23:59:59Z",
            "Far from J2000, where the quadratic term matters most",
        ),
    ]
    return {
        "schema_version": 1,
        "description": (
            "Two-body Kepler motion over 10 revolutions and Greenwich mean sidereal time, "
            "derived by packages/golden/derive.py. See docs/SCIENCE.md §4."
        ),
        "constants": {"mu_earth_m3s2": MU_EARTH},
        "kepler": kepler,
        "gmst": [
            {
                "id": gid,
                "utc": utc,
                "gmst_deg": gmst_deg(utc),
                "tolerance_deg": 1e-9,
                "source": f"IAU-1982 GMST (Vallado eq. 3-47), UT1 = UTC. {note}",
            }
            for gid, utc, note in gmst_epochs
        ],
    }


if __name__ == "__main__":
    here = Path(__file__).resolve().parent
    for name, content in (("transfers.json", build()), ("propagation.json", build_propagation())):
        (here / name).write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {here / name}")
