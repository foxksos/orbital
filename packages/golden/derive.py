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


def bi_elliptic(r1: float, r2: float, rb: float) -> dict[str, float]:
    a1, a2 = (r1 + rb) / 2.0, (r2 + rb) / 2.0
    dv1 = abs(vis_viva(r1, a1) - circular_speed(r1))
    dv2 = abs(vis_viva(rb, a2) - vis_viva(rb, a1))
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
    """Coplanar Hohmann r1 -> r2 plus an inclination change at r2.

    ``separate``: circularize at r2, then rotate the circular velocity by di
    (dv = 2 v sin(di/2)). ``combined_at_apoapsis``: one burn at r2 that both
    circularizes and rotates the plane (law of cosines on the two velocities).
    """
    a_t = (r1 + r2) / 2.0
    v_peri, v_apo = vis_viva(r1, a_t), vis_viva(r2, a_t)
    v1, v2 = circular_speed(r1), circular_speed(r2)
    di = math.radians(di_deg)
    dv1 = v_peri - v1
    if strategy == "separate":
        circularize = v2 - v_apo
        plane = 2.0 * v2 * math.sin(di / 2.0)
        return {
            "delta_v1_ms": dv1,
            "delta_v2_ms": circularize,
            "delta_v3_ms": plane,
            "delta_v_total_ms": dv1 + circularize + plane,
        }
    if strategy == "combined_at_apoapsis":
        dv2 = math.sqrt(v_apo**2 + v2**2 - 2.0 * v_apo * v2 * math.cos(di))
        return {"delta_v1_ms": dv1, "delta_v2_ms": dv2, "delta_v_total_ms": dv1 + dv2}
    raise ValueError(f"unknown strategy {strategy!r}")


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
