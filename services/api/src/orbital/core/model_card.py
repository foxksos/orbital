"""ORBITAL's model card: constants, assumptions and validity limits.

The single source for the assumption texts attached to every result and for
``GET /v1/model-card``. docs/SCIENCE.md explains the same content in prose.
"""

from __future__ import annotations

from typing import Final

from orbital import __version__
from orbital.core.constants import (
    DRAG_WARNING_ALTITUDE_M,
    EARTH_SOI_M,
    J2_EARTH,
    LUNAR_REGION_RADIUS_M,
    MIN_PERIAPSIS_ALTITUDE_M,
    MU_EARTH_M3S2,
    OMEGA_EARTH_RAD_S,
    PERTURBATION_WARNING_RADIUS_M,
    R_EARTH_M,
)
from orbital.core.models import (
    CentralBody,
    FeatureModel,
    ModelCard,
    ModelConstant,
    ModelInfo,
    Notice,
    ValidityLimit,
)
from orbital.core.propellant import ELECTRIC_ISP_S, G0_M_S2, STAGE_FRACTION_LIMIT
from orbital.core.validity import MAX_LOG_MASS_RATIO

DISCLAIMER: Final = (
    "Educational use only. ORBITAL demonstrates idealized orbital mechanics; it is not "
    "mission-planning, navigation or operations software, and its results are not "
    "certified for any real spacecraft."
)
FRAME: Final = (
    "ECI: Earth-centered inertial, J2000-like axes (no precession, nutation or polar motion)."
)
TWO_BODY: Final = "Two-body: Earth is a point mass."
IMPULSIVE: Final = "Impulsive burns: each Δv is instantaneous (no finite-burn or gravity losses)."

NOT_MODELED_TWO_BODY: Final = (
    "Earth's oblateness (J2)",
    "atmospheric drag",
    "the Sun's and Moon's gravity",
    "solar radiation pressure",
)

TRANSFER_GEOMETRY: Final = (
    "Initial and target orbits are circular and share the line of nodes (same RAAN).",
    "Departure at the ascending node (argument of latitude 0°) at t = 0; every burn "
    "happens at a node.",
)

ORBIT_ASSUMPTIONS: Final = (
    TWO_BODY,
    "Orbital elements stay constant (no precession).",
    "Altitude is measured above Earth's equatorial radius (spherical Earth).",
)
HOHMANN_ASSUMPTIONS: Final = (
    TWO_BODY,
    IMPULSIVE,
    *TRANSFER_GEOMETRY,
    "Coplanar transfer along half an ellipse tangent to both orbits.",
)
BI_ELLIPTIC_ASSUMPTIONS: Final = (
    TWO_BODY,
    IMPULSIVE,
    *TRANSFER_GEOMETRY,
    "Two half-ellipses through the intermediate apoapsis r_b; any plane change is "
    "combined with the burn at r_b.",
)
PLANE_CHANGE_ASSUMPTIONS: Final = {
    "combined_at_apoapsis": (
        TWO_BODY,
        IMPULSIVE,
        *TRANSFER_GEOMETRY,
        "The plane change is combined with the burn at the transfer's apoapsis.",
    ),
    "separate": (
        TWO_BODY,
        IMPULSIVE,
        *TRANSFER_GEOMETRY,
        "The plane change is its own burn on the larger circular orbit, where it is cheapest.",
    ),
}
PURE_PLANE_CHANGE_ASSUMPTIONS: Final = (
    TWO_BODY,
    IMPULSIVE,
    "A single burn at a node rotates the circular orbit's plane: Δv = 2 v sin(Δi / 2).",
)
PROPELLANT_ASSUMPTIONS: Final = (
    "Tsiolkovsky's rocket equation, burn after burn: Δv = Isp g0 ln(m_before / m_after).",
    IMPULSIVE,
    "One stage, one engine: no staging, no mass dropped between burns.",
)
COMPARE_ASSUMPTIONS: Final = (
    TWO_BODY,
    IMPULSIVE,
    *TRANSFER_GEOMETRY,
    "All strategies use the same constants and central body.",
)


def _km(meters: float) -> str:
    return f"{meters / 1e3:,.0f} km"


VALIDITY_LIMITS: Final = (
    ValidityLimit(
        code="below_minimum_altitude",
        severity="error",
        condition=f"Periapsis altitude below {_km(MIN_PERIAPSIS_ALTITUDE_M)}",
        explanation="The orbit enters the dense atmosphere or hits the surface.",
    ),
    ValidityLimit(
        code="outside_earth_soi",
        severity="error",
        condition=f"Any radius beyond {_km(EARTH_SOI_M)} (Earth's sphere of influence)",
        explanation="The Sun's gravity dominates there; an Earth-centered two-body model does "
        "not apply.",
    ),
    ValidityLimit(
        code="atmospheric_drag",
        severity="warning",
        condition=f"Periapsis altitude below {_km(DRAG_WARNING_ALTITUDE_M)}",
        explanation="Drag would lower the orbit over time; it is not modeled.",
    ),
    ValidityLimit(
        code="third_body_perturbations",
        severity="warning",
        condition=f"Any radius beyond {_km(PERTURBATION_WARNING_RADIUS_M)}",
        explanation="The Sun's and Moon's gravity become significant; they are not modeled.",
    ),
    ValidityLimit(
        code="moon_ignored",
        severity="warning",
        condition=f"Any radius beyond {_km(LUNAR_REGION_RADIUS_M)} (the Moon's region)",
        explanation="The result is an Earth-centered ellipse, not a lunar transfer.",
    ),
    ValidityLimit(
        code="bi_elliptic_cheaper_available",
        severity="info",
        condition="A bi-elliptic transfer with r_b inside Earth's sphere of influence needs "
        "less Δv than the requested two-impulse transfer",
        explanation="Bi-elliptic transfers trade a much longer flight for less Δv.",
    ),
    ValidityLimit(
        code="bi_elliptic_comparison",
        severity="info",
        condition="Every bi-elliptic result",
        explanation="States the Δv and time difference to the cheapest two-impulse transfer.",
    ),
    ValidityLimit(
        code="mass_ratio_out_of_range",
        severity="error",
        condition=f"Δv / (Isp g0) above {MAX_LOG_MASS_RATIO:.0f}: a mass ratio beyond "
        f"e^{MAX_LOG_MASS_RATIO:.0f}",
        explanation="No rocket reaches it; it is usually a specific impulse in the wrong unit.",
    ),
    ValidityLimit(
        code="beyond_one_stage",
        severity="warning",
        condition=f"Propellant over {STAGE_FRACTION_LIMIT:.0%} of the starting mass",
        explanation="More than a single stage carries: it would need staging.",
    ),
    ValidityLimit(
        code="low_thrust",
        severity="warning",
        condition=f"Specific impulse above {ELECTRIC_ISP_S:,.0f} s (electric propulsion)",
        explanation="Electric thrusters push too gently for impulsive burns: a low-thrust "
        "spiral needs more Δv than an impulsive transfer.",
    ),
    ValidityLimit(
        code="combined_plane_change_cheaper",
        severity="info",
        condition="A separate plane change",
        explanation="States how much combining it with the apoapsis burn would save.",
    ),
)


def model_info(assumptions: tuple[str, ...], notices: list[Notice]) -> ModelInfo:
    return ModelInfo(
        dynamics="two-body" if IMPULSIVE not in assumptions else "two-body, impulsive burns",
        frame=FRAME,
        central_body=CentralBody(mu_m3s2=MU_EARTH_M3S2, radius_m=R_EARTH_M),
        assumptions=list(assumptions),
        notices=notices,
    )


def model_card() -> ModelCard:
    not_modeled = list(NOT_MODELED_TWO_BODY)
    return ModelCard(
        version=__version__,
        disclaimer=DISCLAIMER,
        frame=FRAME,
        constants=[
            ModelConstant(
                name="Earth's gravitational parameter",
                symbol="μ⊕",
                value=MU_EARTH_M3S2,
                unit="m^3 s^-2",
                source="IERS Conventions 2010 (via aerospace-mcp)",
            ),
            ModelConstant(
                name="Earth's equatorial radius",
                symbol="R⊕",
                value=R_EARTH_M,
                unit="m",
                source="WGS-84 (via aerospace-mcp)",
            ),
            ModelConstant(
                name="Earth's J2 zonal harmonic",
                symbol="J2",
                value=J2_EARTH,
                unit="1",
                source="EGM-96 / JGM-3 (via aerospace-mcp): the J2 drift of catalog orbits",
            ),
            ModelConstant(
                name="Earth's rotation rate",
                symbol="ω⊕",
                value=OMEGA_EARTH_RAD_S,
                unit="rad s^-1",
                source="IERS (via aerospace-mcp)",
            ),
            ModelConstant(
                name="Standard gravity",
                symbol="g0",
                value=G0_M_S2,
                unit="m s^-2",
                source="CGPM 1901 (exact): turns a specific impulse into an exhaust velocity",
            ),
            ModelConstant(
                name="Earth's sphere of influence",
                symbol="r_SOI",
                value=EARTH_SOI_M,
                unit="m",
                source="Laplace: a⊕ (m⊕ / m☉)^(2/5), rounded",
            ),
        ],
        features=[
            FeatureModel(
                feature="orbit_properties",
                dynamics="two-body",
                assumptions=list(ORBIT_ASSUMPTIONS),
                not_modeled=not_modeled,
            ),
            FeatureModel(
                feature="hohmann",
                dynamics="two-body, impulsive burns",
                assumptions=list(HOHMANN_ASSUMPTIONS),
                not_modeled=[*not_modeled, "finite burns", "launch"],
            ),
            FeatureModel(
                feature="bi_elliptic",
                dynamics="two-body, impulsive burns",
                assumptions=list(BI_ELLIPTIC_ASSUMPTIONS),
                not_modeled=[*not_modeled, "finite burns"],
            ),
            FeatureModel(
                feature="propellant",
                dynamics="the rocket equation, impulsive burns",
                assumptions=list(PROPELLANT_ASSUMPTIONS),
                not_modeled=[
                    "gravity losses of finite burns",
                    "staging",
                    "propellant margins, residuals and boil-off",
                ],
            ),
            FeatureModel(
                feature="plane_change",
                dynamics="two-body, impulsive burns",
                assumptions=[
                    *PLANE_CHANGE_ASSUMPTIONS["combined_at_apoapsis"][:-1],
                    "combined_at_apoapsis: merged with the burn at the transfer's apoapsis",
                    "separate: its own burn on the larger circular orbit",
                ],
                not_modeled=[
                    *not_modeled,
                    "finite burns",
                    "the optimal split of the plane change between both burns",
                ],
            ),
        ],
        validity_limits=list(VALIDITY_LIMITS),
    )
