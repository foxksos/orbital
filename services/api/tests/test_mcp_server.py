"""orbital-mcp: the tools the assistant calls, exercised over in-process MCP.

The tools wrap ``orbital.core.service``; these tests check the wrapping
(altitudes in km, rounding, error reporting, scene directives) and that the
numbers agree with the REST service and the golden vectors.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from fastmcp import Client
from golden_vectors import cases

from orbital.core import service
from orbital.core.constants import R_EARTH_M
from orbital.core.models import CircularOrbit, HohmannRequest
from orbital.mcp_server import SCENE_TOOLS, mcp
from orbital.mcp_server.server import human_duration

GEO_ALTITUDE_KM = 42_164.0 - R_EARTH_M / 1e3
EXPECTED_TOOLS = {
    "bi_elliptic_sweep",
    "bi_elliptic_transfer",
    "compare_transfers",
    "get_model_card",
    "hohmann_transfer",
    "orbit_properties",
    "plane_change_transfer",
    "show_orbit",
    "show_transfer",
}


def _run(call: Any) -> Any:
    async def run() -> Any:
        async with Client(mcp) as client:
            return await call(client)

    return asyncio.run(run())


def call(name: str, **arguments: Any) -> tuple[bool, Any]:
    """(is_error, parsed result or error text)."""

    async def go(client: Client[Any]) -> Any:
        return await client.call_tool(name, arguments, raise_on_error=False)

    result = _run(go)
    text = result.content[0].text
    return result.is_error, (text if result.is_error else json.loads(text))


def ok(name: str, **arguments: Any) -> Any:
    is_error, value = call(name, **arguments)
    assert not is_error, value
    return value


def error(name: str, **arguments: Any) -> str:
    is_error, value = call(name, **arguments)
    assert is_error, value
    assert isinstance(value, str)
    return value


# ---------------------------------------------------------------- catalogue


def test_lists_exactly_the_planned_tools() -> None:
    async def tools(client: Client[Any]) -> Any:
        return await client.list_tools()

    listed = _run(tools)
    assert {t.name for t in listed} == EXPECTED_TOOLS
    assert SCENE_TOOLS <= EXPECTED_TOOLS
    for tool in listed:
        assert tool.description, tool.name
        assert tool.input_schema.get("additionalProperties") is False, tool.name
        assert tool.annotations is not None, tool.name
        assert tool.annotations.read_only_hint, tool.name


@pytest.mark.parametrize(
    ("seconds", "text"),
    [(0, "0 s"), (59.6, "1 min"), (18_990.13, "5 h 16 min 30 s"), (90_061, "1 d 1 h 1 min 1 s")],
)
def test_human_duration(seconds: float, text: str) -> None:
    assert human_duration(seconds) == text


# ---------------------------------------------------------------- transfers


def test_hohmann_matches_golden_and_rounds_for_display() -> None:
    case = next(c for c in cases("hohmann", "aerospace-mcp") if c.id == "hohmann-leo300-geo")
    assert case.expected is not None
    out = ok(
        "hohmann_transfer",
        initial_altitude_km=(case.inputs["r1_m"] - R_EARTH_M) / 1e3,
        target_altitude_km=(case.inputs["r2_m"] - R_EARTH_M) / 1e3,
    )
    assert out["delta_v_total_ms"] == round(case.expected["delta_v_total_ms"], 1) == 3892.6
    assert [b["delta_v_ms"] for b in out["burns"]] == [2425.7, 1466.8]
    assert out["time_of_flight_s"] == round(case.expected["tof_s"])
    assert out["time_of_flight"] == "5 h 16 min 30 s"
    assert out["burns"][1]["altitude_km"] == pytest.approx(GEO_ALTITUDE_KM, abs=1e-3)
    assert out["notices"] == []
    assert any("Impulsive" in a for a in out["assumptions"])


def test_hohmann_agrees_with_the_rest_service() -> None:
    rest = service.hohmann(
        HohmannRequest(
            initial=CircularOrbit(radius_m=R_EARTH_M + 420e3, inclination_deg=51.64),
            target=CircularOrbit(radius_m=R_EARTH_M + 800e3, inclination_deg=51.64),
            include_trajectory=False,
        )
    )
    out = ok(
        "hohmann_transfer",
        initial_altitude_km=420,
        target_altitude_km=800,
        inclination_deg=51.64,
    )
    assert out["delta_v_total_ms"] == round(rest.result.delta_v_total_ms, 1)
    assert out["assumptions"] == rest.model.assumptions


def test_domain_errors_are_tool_errors_with_their_code() -> None:
    message = error("hohmann_transfer", initial_altitude_km=50, target_altitude_km=800)
    assert message.startswith("below_minimum_altitude: ")
    message = error("hohmann_transfer", initial_altitude_km=300, target_altitude_km=2e6)
    assert message.startswith("outside_earth_soi: ")
    message = error(
        "hohmann_transfer", initial_altitude_km=300, target_altitude_km=300, inclination_deg=10
    )
    assert message.startswith("no_transfer_needed: ")


def test_schema_violations_are_tool_errors() -> None:
    assert "greater than or equal to 0" in error(
        "hohmann_transfer", initial_altitude_km=-5, target_altitude_km=800
    )
    assert error("hohmann_transfer", initial_altitude_km=300, target_altitude_km=800, extra=1)


def test_plane_change_combined_beats_separate() -> None:
    args = {
        "initial_altitude_km": 300,
        "initial_inclination_deg": 28.5,
        "target_altitude_km": GEO_ALTITUDE_KM,
        "target_inclination_deg": 0,
    }
    combined = ok("plane_change_transfer", **args)
    separate = ok("plane_change_transfer", strategy="separate", **args)
    assert combined["strategy"] == "Hohmann, plane change combined at apoapsis"
    assert separate["strategy"] == "Hohmann + separate plane change"
    assert combined["delta_v_total_ms"] < separate["delta_v_total_ms"]
    assert [n["code"] for n in separate["notices"]] == ["combined_plane_change_cheaper"]
    assert separate["burns"][-1]["plane_change_deg"] == 28.5


def test_equal_altitudes_give_a_pure_plane_change() -> None:
    out = ok(
        "plane_change_transfer",
        initial_altitude_km=500,
        initial_inclination_deg=50,
        target_altitude_km=500,
        target_inclination_deg=60,
    )
    assert out["strategy"] == "Pure plane change (one burn)"
    assert len(out["burns"]) == 1


def test_bi_elliptic_reports_its_intermediate_apoapsis() -> None:
    out = ok(
        "bi_elliptic_transfer",
        initial_altitude_km=300,
        target_altitude_km=384_400 - R_EARTH_M / 1e3,
        intermediate_apoapsis_altitude_km=768_800 - R_EARTH_M / 1e3,
    )
    assert out["intermediate_apoapsis_radius_km"] == pytest.approx(768_800, abs=1e-3)
    assert [b["role"] for b in out["burns"]] == ["departure", "intermediate", "arrival"]
    assert "bi_elliptic_comparison" in {n["code"] for n in out["notices"]}


def test_compare_coplanar_runs_hohmann_and_explains_missing_bi_elliptic() -> None:
    out = ok("compare_transfers", initial_altitude_km=300, target_altitude_km=GEO_ALTITUDE_KM)
    assert [o["key"] for o in out["outcomes"]] == ["hohmann"]
    assert out["lowest_delta_v"] == out["shortest_time"] == "hohmann"
    assert "bi_elliptic_sweep" in out["bi_elliptic"]


def test_compare_inclined_runs_both_plane_changes_and_bi_elliptic() -> None:
    out = ok(
        "compare_transfers",
        initial_altitude_km=300,
        initial_inclination_deg=28.5,
        target_altitude_km=GEO_ALTITUDE_KM,
        intermediate_apoapsis_altitude_km=100_000,
    )
    keys = [o["key"] for o in out["outcomes"]]
    assert keys == ["plane_change_separate", "plane_change_combined", "bi_elliptic"]
    dv = {o["key"]: o["delta_v_total_ms"] for o in out["outcomes"]}
    assert out["lowest_delta_v"] == min(dv, key=lambda k: dv[k])
    above = {o["key"]: o["delta_v_above_lowest_ms"] for o in out["outcomes"]}
    assert above[out["lowest_delta_v"]] == 0
    assert above["plane_change_separate"] == pytest.approx(
        dv["plane_change_separate"] - dv["plane_change_combined"], abs=0.11
    )
    assert min(o["time_above_shortest_s"] for o in out["outcomes"]) == 0
    assert "bi_elliptic" not in out


def test_compare_reports_an_inapplicable_strategy_per_outcome() -> None:
    out = ok(
        "compare_transfers",
        initial_altitude_km=300,
        target_altitude_km=GEO_ALTITUDE_KM,
        intermediate_apoapsis_altitude_km=1_000,
    )
    bi = next(o for o in out["outcomes"] if o["key"] == "bi_elliptic")
    assert bi["error"].startswith("intermediate_radius_too_small: ")
    assert out["lowest_delta_v"] == "hohmann"


def test_sweep_first_cheaper_sample_is_consistent() -> None:
    out = ok(
        "bi_elliptic_sweep",
        initial_altitude_km=300,
        target_altitude_km=384_400 - R_EARTH_M / 1e3,
        points=16,
    )
    samples = out["samples"]
    assert len(samples) == 16
    cheaper = [s for s in samples if s["cheaper_than_baseline"]]
    assert out["first_cheaper_sample"] == cheaper[0]
    assert all(s["delta_v_total_ms"] < out["baseline"]["delta_v_total_ms"] for s in cheaper)
    assert out["lowest_delta_v"]["delta_v_total_ms"] == min(s["delta_v_total_ms"] for s in samples)


def test_sweep_without_a_cheaper_sample() -> None:
    """At r_b = r2 the bi-elliptic transfer is a Hohmann transfer: equal Δv up to
    rounding noise, which must not count as cheaper."""
    out = ok("bi_elliptic_sweep", initial_altitude_km=300, target_altitude_km=800, points=8)
    assert out["samples"][0]["delta_v_total_ms"] == out["baseline"]["delta_v_total_ms"]
    assert out["first_cheaper_sample"] is None
    assert not any(s["cheaper_than_baseline"] for s in out["samples"])


# ---------------------------------------------------------------- orbits


def test_orbit_properties_of_a_transfer_orbit() -> None:
    out = ok(
        "orbit_properties",
        periapsis_altitude_km=200,
        apoapsis_altitude_km=35_786,
        inclination_deg=27,
    )
    assert out["periapsis_altitude_km"] == 200
    assert out["apoapsis_altitude_km"] == 35_786
    assert out["state"]["speed_ms"] == out["periapsis_speed_ms"]
    assert out["period"] == human_duration(out["period_s"])
    assert [n["code"] for n in out["notices"]] == ["atmospheric_drag"]


def test_orbit_properties_rejects_swapped_apsides() -> None:
    message = error("orbit_properties", periapsis_altitude_km=1_000, apoapsis_altitude_km=500)
    assert message.startswith("invalid_apsides: ")


def test_model_card_tool_returns_the_model_card() -> None:
    out = ok("get_model_card")
    assert {"disclaimer", "constants", "features", "validity_limits"} <= out.keys()


# ---------------------------------------------------------------- scene


def test_show_orbit_returns_a_directive() -> None:
    out = ok(
        "show_orbit",
        periapsis_altitude_km=500,
        apoapsis_altitude_km=39_000,
        inclination_deg=63.4,
        arg_periapsis_deg=270,
    )
    assert out["scene"] == {
        "kind": "orbit",
        "periapsis_altitude_km": 500,
        "apoapsis_altitude_km": 39_000,
        "inclination_deg": 63.4,
        "raan_deg": 0,
        "arg_periapsis_deg": 270,
    }


def test_show_orbit_checks_validity() -> None:
    assert error("show_orbit", periapsis_altitude_km=50, apoapsis_altitude_km=500).startswith(
        "below_minimum_altitude: "
    )


def test_show_transfer_returns_a_directive() -> None:
    out = ok(
        "show_transfer",
        initial_altitude_km=300,
        initial_inclination_deg=28.5,
        target_altitude_km=GEO_ALTITUDE_KM,
        strategy="plane_change_combined",
    )
    assert out["scene"]["kind"] == "transfer"
    assert out["scene"]["strategy"] == "plane_change_combined"
    assert out["scene"]["intermediate_apoapsis_altitude_km"] is None


@pytest.mark.parametrize(
    ("arguments", "code"),
    [
        ({"strategy": "bi_elliptic"}, "missing_intermediate"),
        ({"strategy": "plane_change_separate"}, "no_plane_change"),
        ({"strategy": "hohmann", "target_inclination_deg": 10}, "orbits_not_coplanar"),
    ],
)
def test_show_transfer_refuses_inapplicable_strategies(
    arguments: dict[str, Any], code: str
) -> None:
    message = error("show_transfer", initial_altitude_km=300, target_altitude_km=800, **arguments)
    assert message.startswith(f"{code}: ")
