"""Physical constants and validity limits (docs/SCIENCE.md §1 and §3).

Earth's constants are re-exported from aerospace-mcp so that ORBITAL's own
calculations and the aerospace-mcp functions it calls use identical values.
"""

from __future__ import annotations

import math
from typing import Final

from aerospace_mcp.integrations import orbits as _aerospace_orbits

#: Earth's gravitational parameter, m^3 s^-2 (IERS Conventions 2010).
MU_EARTH_M3S2: Final[float] = float(_aerospace_orbits.MU_EARTH)
#: Earth's equatorial radius, m (WGS-84).
R_EARTH_M: Final[float] = float(_aerospace_orbits.R_EARTH)
#: Earth's J2 zonal harmonic (EGM-96 / JGM-3).
J2_EARTH: Final[float] = float(_aerospace_orbits.J2_EARTH)
#: Earth's rotation rate, rad s^-1 (IERS).
OMEGA_EARTH_RAD_S: Final[float] = float(_aerospace_orbits.OMEGA_EARTH)

#: Earth's sphere of influence (Laplace), rounded: a⊕ (m⊕/m☉)^(2/5) ≈ 924,540 km.
EARTH_SOI_M: Final = 924_500e3
#: Below this periapsis altitude an orbit enters the dense atmosphere: error.
MIN_PERIAPSIS_ALTITUDE_M: Final = 100e3
#: Below this altitude drag would decay the orbit (not modeled): warning.
DRAG_WARNING_ALTITUDE_M: Final = 300e3
#: Beyond this radius Sun and Moon perturbations are significant: warning.
PERTURBATION_WARNING_RADIUS_M: Final = 200_000e3
#: Beyond this radius an orbit reaches the Moon's region: lunar perigee
#: (≈356,400 km) minus the Moon's sphere of influence (≈66,100 km), rounded.
LUNAR_REGION_RADIUS_M: Final = 290_000e3
#: Radii closer than this are the same orbit.
SAME_RADIUS_TOLERANCE_M: Final = 1.0
#: Inclination differences below this are coplanar.
SAME_INCLINATION_TOLERANCE_DEG: Final = 1e-9

MIN_ORBIT_RADIUS_M: Final = R_EARTH_M + MIN_PERIAPSIS_ALTITUDE_M
TWO_PI: Final = 2.0 * math.pi
