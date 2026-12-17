"""Hypothesis strategies for physically valid inputs."""

from __future__ import annotations

import math

from hypothesis import strategies as st

from orbital.core.constants import EARTH_SOI_M, MIN_ORBIT_RADIUS_M


def radii() -> st.SearchStrategy[float]:
    """Circular-orbit radii from 100 km altitude to Earth's sphere of influence, log-uniform."""
    low, high = math.log(MIN_ORBIT_RADIUS_M), math.log(EARTH_SOI_M)
    return st.floats(low, high).map(math.exp)


def angles(upper: float = 2 * math.pi) -> st.SearchStrategy[float]:
    return st.floats(0.0, upper, exclude_max=True)


def inclinations() -> st.SearchStrategy[float]:
    return st.floats(0.0, math.pi)


def eccentricities() -> st.SearchStrategy[float]:
    return st.floats(0.0, 0.95)
