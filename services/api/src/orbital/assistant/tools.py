"""Which MCP tools the assistant may call, and how they are presented to Claude.

- **orbital-mcp** (ours): every tool. They take altitudes in km, return values
  rounded for display and carry their assumptions.
- **aerospace-mcp** (pinned upstream): only tools ORBITAL has characterized
  and has no equivalent for. ``hohmann_transfer`` stays hidden because
  orbital-mcp's version adds validity notices and reports Δv magnitudes
  (upstream signs them). J2 propagation, ground tracks, rendezvous and
  Lambert arrive with M5, once each has its assumptions and golden tests.
  The full set ORBITAL relies on is ``orbital.dependencies.AEROSPACE_MCP_ALLOWLIST``.
"""

from __future__ import annotations

from typing import Any, Final

from pydantic import BaseModel, ConfigDict, Field

from orbital.assistant.bridge import ServerSpec, ToolAdapter, ToolCatalog
from orbital.core.constants import R_EARTH_M
from orbital.dependencies import AEROSPACE_MCP_ALLOWLIST
from orbital.mcp_server import SCENE_TOOLS
from orbital.mcp_server import mcp as orbital_mcp

ASSISTANT_AEROSPACE_TOOLS: Final = frozenset({"convert_units", "state_vector_to_elements"})
assert ASSISTANT_AEROSPACE_TOOLS <= AEROSPACE_MCP_ALLOWLIST


# A strict schema for aerospace-mcp's ``state_vector_to_elements``, whose own
# schema is an untyped object. (No docstring: it would become the schema's
# description, which Claude reads.)
class StateVectorArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    position_km: tuple[float, float, float] = Field(
        description="ECI position (x, y, z) from Earth's center, km."
    )
    velocity_ms: tuple[float, float, float] = Field(description="ECI velocity (vx, vy, vz), m/s.")


def _state_vector_upstream(arguments: StateVectorArguments) -> dict[str, Any]:
    return {
        "state_vector": {
            "position_m": [x * 1e3 for x in arguments.position_km],
            "velocity_ms": list(arguments.velocity_ms),
        }
    }


def _round(value: float, digits: int) -> float:
    rounded = round(value, digits)
    return 0.0 if rounded == 0 else rounded


def _elements_result(data: dict[str, Any]) -> dict[str, Any]:
    """aerospace-mcp's elements in ORBITAL's units, without its placeholder epoch."""
    a_m = float(data["semi_major_axis_m"])
    e = float(data["eccentricity"])
    out: dict[str, Any] = {
        "orbit_type": "elliptical (bound)" if e < 1 else "hyperbolic (escapes Earth)",
        "semi_major_axis_km": _round(a_m / 1e3, 3),
        "eccentricity": _round(e, 6),
        "inclination_deg": _round(float(data["inclination_deg"]), 2),
        "raan_deg": _round(float(data["raan_deg"]), 2),
        "arg_periapsis_deg": _round(float(data["arg_periapsis_deg"]), 2),
        "true_anomaly_deg": _round(float(data["true_anomaly_deg"]), 2),
        "periapsis_altitude_km": _round((a_m * (1 - e) - R_EARTH_M) / 1e3, 3),
    }
    if e < 1:
        out["apoapsis_altitude_km"] = _round((a_m * (1 + e) - R_EARTH_M) / 1e3, 3)
    out["frame"] = "ECI (J2000)"
    out["notes"] = [
        "Two-body osculating elements at this state (computed by aerospace-mcp).",
        "RAAN and argument of periapsis are undefined for equatorial or circular orbits; "
        "they are then reported as 0.",
    ]
    return out


STATE_VECTOR_ADAPTER: Final = ToolAdapter(
    arguments=StateVectorArguments,
    to_upstream=_state_vector_upstream,
    description=(
        "Classical orbital elements from an ECI state vector (position in km, velocity in m/s), "
        "computed by aerospace-mcp with a two-body model. Returns the semi-major axis, "
        "eccentricity, angles, and periapsis/apoapsis altitudes; a hyperbolic (escape) state "
        "has eccentricity > 1 and a negative semi-major axis."
    ),
    result=_elements_result,
)


def _significant(value: Any, digits: int = 10) -> Any:
    return float(f"{value:.{digits}g}") if isinstance(value, float) else value


#: Upstream returns binary float noise (160.93439999999998); 10 significant
#: digits are exact for every conversion factor it uses.
CONVERT_UNITS_ADAPTER: Final = ToolAdapter(
    result=lambda data: {key: _significant(value) for key, value in data.items()}
)


def server_specs() -> list[ServerSpec]:
    from aerospace_mcp.fastmcp_server import mcp as aerospace_mcp

    return [
        ServerSpec(
            name="aerospace-mcp",
            server=aerospace_mcp,
            allowlist=ASSISTANT_AEROSPACE_TOOLS,
            adapters={
                "convert_units": CONVERT_UNITS_ADAPTER,
                "state_vector_to_elements": STATE_VECTOR_ADAPTER,
            },
        ),
        ServerSpec(
            name="orbital-mcp",
            server=orbital_mcp,
            allowlist=frozenset(
                {
                    "bi_elliptic_sweep",
                    "bi_elliptic_transfer",
                    "compare_transfers",
                    "get_model_card",
                    "hohmann_transfer",
                    "orbit_properties",
                    "plane_change_transfer",
                    *SCENE_TOOLS,
                }
            ),
            scene_tools=SCENE_TOOLS,
        ),
    ]


async def load_catalog() -> ToolCatalog:
    return await ToolCatalog.load(server_specs())
