"""Upgrade gate for the pinned computational dependencies (docs/adr/0002).

aerospace-mcp is alpha software: every upgrade of it, or of fastmcp, must keep
these tests green. They compare the library against the independently derived
golden vectors and check the upstream tools ORBITAL relies on or plans to use.
"""

from __future__ import annotations

import asyncio
import json
import math
from typing import Any

import pytest
from aerospace_mcp.integrations import orbits
from golden_vectors import GoldenCase, cases

from orbital.dependencies import AEROSPACE_MCP_ALLOWLIST


@pytest.mark.parametrize("case", cases("hohmann", "aerospace-mcp"), ids=lambda c: c.id)
def test_hohmann_matches_golden(case: GoldenCase) -> None:
    result = orbits.hohmann_transfer(case.inputs["r1_m"], case.inputs["r2_m"])

    # Upstream signs the burns (negative when descending); ORBITAL reports magnitudes.
    descending = case.inputs["r2_m"] < case.inputs["r1_m"]
    assert (result["delta_v1_ms"] < 0) == descending
    assert abs(result["delta_v1_ms"]) == case.approx("delta_v1_ms")
    assert abs(result["delta_v2_ms"]) == case.approx("delta_v2_ms")
    assert result["total_delta_v_ms"] == case.approx("delta_v_total_ms")
    assert result["transfer_time_s"] == case.approx("tof_s")


def _elements(inputs: dict[str, Any]) -> Any:
    return orbits.OrbitElements(
        semi_major_axis_m=inputs["semi_major_axis_m"],
        eccentricity=inputs["eccentricity"],
        inclination_deg=inputs.get("inclination_deg", 0.0),
        raan_deg=0.0,
        arg_periapsis_deg=0.0,
        true_anomaly_deg=0.0,
        epoch_utc="2026-01-01T00:00:00Z",
    )


@pytest.mark.parametrize("case", cases("orbit_period", "aerospace-mcp"), ids=lambda c: c.id)
def test_orbit_period_matches_golden(case: GoldenCase) -> None:
    properties = orbits.calculate_orbit_properties(_elements(case.inputs))
    assert properties.period_s == case.approx("period_s")


@pytest.mark.parametrize("case", cases("j2_raan_drift", "aerospace-mcp"), ids=lambda c: c.id)
def test_j2_nodal_regression_matches_secular_theory(case: GoldenCase) -> None:
    elements = _elements(case.inputs)
    states = orbits.propagate_orbit_j2(
        orbits.elements_to_state_vector(elements),
        case.inputs["duration_s"],
        case.inputs["time_step_s"],
    )
    final = orbits.state_vector_to_elements(states[-1])
    raan_change = math.remainder(final.raan_deg - elements.raan_deg, 360.0)

    assert raan_change == case.approx("raan_change_deg")


def test_orbit_properties_apsides_are_altitudes() -> None:
    """Characterizes upstream naming: ``periapsis_m``/``apoapsis_m`` are altitudes above
    R_EARTH, not radii, and a periapsis below the surface comes back negative without
    complaint. ORBITAL computes radii itself and names fields unambiguously."""
    elements = _elements({"semi_major_axis_m": 7_000_000.0, "eccentricity": 0.1})
    properties = orbits.calculate_orbit_properties(elements)
    assert properties.periapsis_m == pytest.approx(7_000_000.0 * 0.9 - orbits.R_EARTH)
    assert properties.periapsis_m < 0


def _mcp(call: Any) -> Any:
    """Run ``call(client)`` against aerospace-mcp's server over in-process MCP."""
    from aerospace_mcp.fastmcp_server import mcp
    from fastmcp import Client

    async def run() -> Any:
        async with Client(mcp) as client:
            return await call(client)

    return asyncio.run(run())


def test_mcp_server_exposes_the_allowlisted_tools() -> None:
    async def list_names(client: Any) -> set[str]:
        return {tool.name for tool in await client.list_tools()}

    missing = AEROSPACE_MCP_ALLOWLIST - _mcp(list_names)
    assert not missing, f"aerospace-mcp no longer exposes: {sorted(missing)}"


def test_mcp_hohmann_call_matches_golden() -> None:
    case = cases("hohmann", "aerospace-mcp")[0]

    async def call(client: Any) -> Any:
        return await client.call_tool("hohmann_transfer", case.inputs)

    result = _mcp(call)
    assert result.is_error is False
    assert json.loads(result.content[0].text)["total_delta_v_ms"] == case.approx("delta_v_total_ms")


def test_mcp_errors_still_arrive_as_successes() -> None:
    """Characterizes upstream gap 2 (docs/ARCHITECTURE.md §1.4).

    aerospace-mcp reports a failed calculation as a successful call with plain
    text. ORBITAL's MCP bridge (M4) must normalize this. If this test starts
    failing, upstream has fixed it and the bridge can be simplified.
    """

    async def call(client: Any) -> Any:
        return await client.call_tool(
            "hohmann_transfer", {"r1_m": -1.0, "r2_m": 42_164_000.0}, raise_on_error=False
        )

    result = _mcp(call)
    assert result.is_error is False
    assert result.content[0].text.startswith("Hohmann transfer error:")
