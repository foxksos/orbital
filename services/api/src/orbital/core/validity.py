"""Validity guards (docs/SCIENCE.md §3).

Errors stop a calculation the model cannot answer. Notices travel with a
result to say where the model's assumptions are strained. The codes match
``model_card.VALIDITY_LIMITS``; a test keeps the two in sync.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from orbital.core.constants import (
    DRAG_WARNING_ALTITUDE_M,
    EARTH_SOI_M,
    LUNAR_REGION_RADIUS_M,
    MIN_ORBIT_RADIUS_M,
    MIN_PERIAPSIS_ALTITUDE_M,
    PERTURBATION_WARNING_RADIUS_M,
    R_EARTH_M,
)
from orbital.core.errors import DomainError
from orbital.core.models import Notice

Loc = Sequence[str | int]


def km(meters: float, decimals: int = 0) -> str:
    return f"{meters / 1e3:,.{decimals}f} km"


def require_radius(radius_m: float, loc: Loc, what: str) -> None:
    """``what`` names the radius for the message, e.g. "initial orbit radius"."""
    if radius_m < MIN_ORBIT_RADIUS_M:
        raise DomainError(
            "below_minimum_altitude",
            f"The {what} ({km(radius_m, 1)}) is {km(radius_m - R_EARTH_M, 1)} above Earth's "
            f"equatorial radius. ORBITAL needs at least {km(MIN_PERIAPSIS_ALTITUDE_M)}: lower "
            "orbits enter the dense atmosphere or hit the surface.",
            loc,
        )
    if radius_m > EARTH_SOI_M:
        raise DomainError(
            "outside_earth_soi",
            f"The {what} ({km(radius_m)}) lies beyond Earth's sphere of influence "
            f"({km(EARTH_SOI_M)}). The Sun's gravity dominates there, so an Earth-centered "
            "two-body model does not apply.",
            loc,
        )


#: Beyond this Δv / (Isp g0), the mass ratio e^x is no rocket's (e^50 is about 5e21), and
#: the numbers stop being finite soon after.
MAX_LOG_MASS_RATIO: Final = 50.0


def require_mass_ratio(total_delta_v_m_s: float, exhaust_velocity_m_s: float) -> None:
    """Refuse a Δv the rocket equation cannot sensibly answer at this exhaust velocity."""
    x = total_delta_v_m_s / exhaust_velocity_m_s
    if not x <= MAX_LOG_MASS_RATIO:
        raise DomainError(
            "mass_ratio_out_of_range",
            f"{total_delta_v_m_s:,.0f} m/s at an exhaust velocity of "
            f"{exhaust_velocity_m_s:,.1f} m/s would need a mass ratio of e^{x:,.0f}: no "
            "rocket carries that. Check the specific impulse, in seconds.",
            ("isp_s",),
        )


def require_conic(semi_major_axis_m: float, eccentricity: float, loc: Loc) -> None:
    require_radius(semi_major_axis_m * (1.0 - eccentricity), loc, "periapsis radius")
    require_radius(semi_major_axis_m * (1.0 + eccentricity), loc, "apoapsis radius")


def range_notices(min_radius_m: float, max_radius_m: float) -> list[Notice]:
    """Warnings for the lowest and highest points of a scenario."""
    notices: list[Notice] = []
    if min_radius_m - R_EARTH_M < DRAG_WARNING_ALTITUDE_M:
        notices.append(
            Notice(
                code="atmospheric_drag",
                severity="warning",
                message=f"The lowest point is {km(min_radius_m - R_EARTH_M)} up. Atmospheric "
                "drag would lower this orbit over time; ORBITAL does not model drag.",
            )
        )
    if max_radius_m > PERTURBATION_WARNING_RADIUS_M:
        notices.append(
            Notice(
                code="third_body_perturbations",
                severity="warning",
                message=f"The trajectory reaches {km(max_radius_m)}. Beyond "
                f"{km(PERTURBATION_WARNING_RADIUS_M)} the Sun's and Moon's gravity are "
                "significant; ORBITAL does not model them.",
            )
        )
    if max_radius_m > LUNAR_REGION_RADIUS_M:
        notices.append(
            Notice(
                code="moon_ignored",
                severity="warning",
                message="The trajectory reaches the Moon's distance, but the Moon's gravity is "
                "ignored: this is an Earth-centered ellipse, not a lunar transfer.",
            )
        )
    return notices
