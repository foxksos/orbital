"""Propellant for a sequence of burns: Tsiolkovsky's rocket equation.

    Δv = Isp g0 ln(m_before / m_after)

burn after burn, each starting from the mass the one before left (Curtis,
*Orbital Mechanics for Engineering Students*, ch. 11; Sutton and Biblarz,
*Rocket Propulsion Elements*, ch. 4). Burns are impulsive, as the
transfers that ask for them: a long burn at low thrust loses some Δv to
gravity, which this leaves out. g0 is standard gravity, exact by definition
(CGPM 1901), not the local gravity anywhere.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Literal

from orbital.core.validity import require_mass_ratio

#: Standard gravity, m/s^2 (exact): it turns a specific impulse in seconds into an
#: exhaust velocity.
G0_M_S2: Final = 9.80665
#: More propellant than this share of the starting mass is beyond what one stage carries.
STAGE_FRACTION_LIMIT: Final = 0.9
#: Above this specific impulse the engine is electric: too gentle for impulsive burns.
ELECTRIC_ISP_S: Final = 1_000.0

MassIs = Literal["start", "final"]


@dataclass(frozen=True)
class BurnPropellant:
    delta_v_m_s: float
    mass_before_kg: float
    mass_after_kg: float

    @property
    def propellant_kg(self) -> float:
        return self.mass_before_kg - self.mass_after_kg


@dataclass(frozen=True)
class Budget:
    burns: tuple[BurnPropellant, ...]
    exhaust_velocity_m_s: float

    @property
    def start_mass_kg(self) -> float:
        return self.burns[0].mass_before_kg if self.burns else 0.0

    @property
    def final_mass_kg(self) -> float:
        return self.burns[-1].mass_after_kg if self.burns else 0.0

    @property
    def propellant_kg(self) -> float:
        return self.start_mass_kg - self.final_mass_kg

    @property
    def propellant_fraction(self) -> float:
        return self.propellant_kg / self.start_mass_kg if self.burns else 0.0


def budget(
    delta_vs_m_s: Sequence[float], mass_kg: float, isp_s: float, mass_is: MassIs = "start"
) -> Budget:
    """Propellant burn by burn. ``mass_kg`` is the mass before the first burn (``start``) or
    after the last one (``final``: dry mass and payload, the propellant to carry is found)."""
    if not (mass_kg > 0 and math.isfinite(mass_kg)):
        raise ValueError(f"the mass must be positive, not {mass_kg}")
    if not (isp_s > 0 and math.isfinite(isp_s)):
        raise ValueError(f"the specific impulse must be positive, not {isp_s}")
    if any(not (dv >= 0 and math.isfinite(dv)) for dv in delta_vs_m_s):
        raise ValueError("every Δv must be zero or more")
    ve = isp_s * G0_M_S2
    # Before exp(): a tiny Isp or a huge Δv would overflow it, or leave no final mass.
    require_mass_ratio(sum(delta_vs_m_s), ve)
    mass = mass_kg if mass_is == "start" else mass_kg * math.exp(sum(delta_vs_m_s) / ve)
    burns = []
    for dv in delta_vs_m_s:
        after = mass * math.exp(-dv / ve)
        burns.append(BurnPropellant(delta_v_m_s=dv, mass_before_kg=mass, mass_after_kg=after))
        mass = after
    return Budget(burns=tuple(burns), exhaust_velocity_m_s=ve)
