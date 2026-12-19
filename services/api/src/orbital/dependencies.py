"""Runtime facts about ORBITAL's computational dependencies."""

from __future__ import annotations

import functools
import importlib
import logging
import math
from importlib.metadata import PackageNotFoundError, version
from typing import Final

logger = logging.getLogger(__name__)

#: Packages whose installed versions are reported by ``/health``.
TRACKED_PACKAGES: Final = ("aerospace-mcp", "fastmcp", "anthropic", "fastapi", "pydantic")

#: aerospace-mcp tools ORBITAL relies on now or in milestone M5
#: (docs/ARCHITECTURE.md §4). The assistant exposes a subset of them
#: (``orbital.assistant.tools``); the server's other tools (aviation,
#: discovery, LLM helpers) are never exposed. tests/test_dependency_gate.py
#: fails if an upgrade drops one.
AEROSPACE_MCP_ALLOWLIST: Final = frozenset(
    {
        "calculate_ground_track",
        "convert_units",
        "elements_to_state_vector",
        "hohmann_transfer",
        "lambert_problem_solver",
        "orbital_rendezvous_planning",
        "propagate_orbit_j2",
        "state_vector_to_elements",
    }
)

# Sanity case for the native core: Hohmann 300 km circular -> GEO radius.
_SANITY_R1_M: Final = 6_678_137.0
_SANITY_R2_M: Final = 42_164_000.0
_MU_EARTH_M3S2: Final = 3.986004418e14
_SANITY_TOTAL_DV_RANGE_MS: Final = (3_890.0, 3_895.0)  # exact value: 3892.554 m/s


def package_version(name: str) -> str | None:
    """Installed version of a distribution, or ``None`` if it is not installed."""
    try:
        return version(name)
    except PackageNotFoundError:
        return None


@functools.cache
def native_core_ok() -> bool:
    """Whether aerospace-mcp's compiled core loads and returns a sane Hohmann result.

    Cached: an import failure or a broken wheel does not heal at runtime.
    """
    try:
        native = importlib.import_module("aerospace_mcp._native")
        total_dv = float(native.hohmann_transfer(_SANITY_R1_M, _SANITY_R2_M, _MU_EARTH_M3S2)[2])
    except Exception:
        logger.exception("aerospace-mcp native core failed to load or run")
        return False
    low, high = _SANITY_TOTAL_DV_RANGE_MS
    ok = math.isfinite(total_dv) and low < total_dv < high
    if not ok:
        logger.error("aerospace-mcp native core returned an implausible Hohmann Δv: %s", total_dv)
    return ok
