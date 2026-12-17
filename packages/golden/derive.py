"""Derive ORBITAL's golden test vectors from textbook closed forms.

This script is deliberately independent of aerospace-mcp and of ORBITAL's own
code: it uses only the Python standard library and the equations written
below, so tests that compare an implementation against ``transfers.json``
compare it against an independent derivation (docs/SCIENCE.md §4).

Run from the repository root:

    python3 packages/golden/derive.py

It rewrites ``packages/golden/transfers.json``. Review the diff: a changed
value means a changed equation or constant, never a formatting detail.
"""

from __future__ import annotations

import json
import math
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


if __name__ == "__main__":
    out = Path(__file__).resolve().parent / "transfers.json"
    out.write_text(json.dumps(build(), indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out}")
