"""The MCP bridge: allowlist, stable definitions, argument checks, error normalization."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from fastmcp import FastMCP
from pydantic import BaseModel, ConfigDict

from orbital.assistant.bridge import (
    MAX_RESULT_CHARS,
    Bridge,
    BridgeConfigError,
    ServerSpec,
    ToolAdapter,
    ToolCatalog,
    ToolOutcome,
)
from orbital.assistant.tools import load_catalog, server_specs

EXPECTED = [
    "bi_elliptic_sweep",
    "bi_elliptic_transfer",
    "compare_transfers",
    "convert_units",
    "get_model_card",
    "hohmann_transfer",
    "orbit_properties",
    "plane_change_transfer",
    "show_orbit",
    "show_transfer",
    "state_vector_to_elements",
]


def run[T](coroutine: Awaitable[T]) -> T:
    async def wrap() -> T:
        return await coroutine

    return asyncio.run(wrap())


def call_with(
    catalog_factory: Callable[[], Awaitable[ToolCatalog]],
    name: str,
    arguments: Any,
    timeout_s: float = 5.0,
) -> ToolOutcome:
    async def go() -> ToolOutcome:
        catalog = await catalog_factory()
        async with catalog.connect(timeout_s=timeout_s) as bridge:
            assert isinstance(bridge, Bridge)
            return await bridge.call(name, arguments)

    return run(go())


def call(name: str, arguments: Any) -> ToolOutcome:
    return call_with(load_catalog, name, arguments)


# ---------------------------------------------------------------- catalogue


def test_exposes_exactly_the_allowlist_sorted() -> None:
    catalog = run(load_catalog())
    assert [t.name for t in catalog.tools] == EXPECTED
    servers = {t.name: t.server for t in catalog.tools}
    assert servers["convert_units"] == "aerospace-mcp"
    assert servers["hohmann_transfer"] == "orbital-mcp"  # not upstream's signed-Δv version
    assert {t.name for t in catalog.tools if t.scene} == {"show_orbit", "show_transfer"}


def test_definitions_are_byte_identical_across_loads() -> None:
    """The tool block is the head of the prompt-cache prefix."""
    first = json.dumps(run(load_catalog()).definitions())
    second = json.dumps(run(load_catalog()).definitions())
    assert first == second


def test_definitions_stream_inputs_and_carry_no_titles() -> None:
    for definition in run(load_catalog()).definitions():
        assert set(definition) == {"name", "description", "input_schema", "eager_input_streaming"}
        assert definition["eager_input_streaming"] is True
        assert definition["input_schema"]["type"] == "object"
        assert '"title"' not in json.dumps(definition["input_schema"]), definition["name"]


def test_adapter_replaces_the_loose_upstream_schema() -> None:
    catalog = run(load_catalog())
    tool = catalog.get("state_vector_to_elements")
    assert tool is not None
    assert set(tool.input_schema["properties"]) == {"position_km", "velocity_ms"}
    assert tool.input_schema["additionalProperties"] is False
    assert "description" not in tool.input_schema


def _spec(**overrides: Any) -> ServerSpec:
    server: FastMCP = FastMCP("t")

    @server.tool
    def ping() -> dict[str, str]:
        return {"pong": "yes"}

    values: dict[str, Any] = {"name": "t", "server": server, "allowlist": frozenset({"ping"})}
    values.update(overrides)
    return ServerSpec(**values)


def test_missing_allowlisted_tool_fails_at_load() -> None:
    with pytest.raises(BridgeConfigError, match="does not offer"):
        run(ToolCatalog.load([_spec(allowlist=frozenset({"ping", "pong"}))]))


def test_adapter_for_a_hidden_tool_fails_at_load() -> None:
    with pytest.raises(BridgeConfigError, match="not allowlisted"):
        run(ToolCatalog.load([_spec(adapters={"other": ToolAdapter()})]))


def test_duplicate_names_across_servers_fail_at_load() -> None:
    with pytest.raises(BridgeConfigError, match="exposed twice"):
        run(ToolCatalog.load([_spec(name="a"), _spec(name="b")]))


def test_real_specs_cover_both_servers() -> None:
    assert [s.name for s in server_specs()] == ["aerospace-mcp", "orbital-mcp"]


# ---------------------------------------------------------------- calls


def test_successful_call_returns_compact_json_and_data() -> None:
    outcome = call("hohmann_transfer", {"initial_altitude_km": 300, "target_altitude_km": 35_786})
    assert outcome.ok
    assert outcome.server == "orbital-mcp"
    assert outcome.data["delta_v_total_ms"] == 3892.6
    assert outcome.content == json.dumps(outcome.data, separators=(",", ":"), ensure_ascii=False)
    assert outcome.scene is None
    assert outcome.duration_ms >= 0


def test_domain_error_becomes_an_error_result() -> None:
    outcome = call("hohmann_transfer", {"initial_altitude_km": 50, "target_altitude_km": 800})
    assert not outcome.ok
    assert outcome.content.startswith("below_minimum_altitude: ")


def test_schema_error_text_has_no_documentation_links() -> None:
    outcome = call("hohmann_transfer", {"initial_altitude_km": -1, "target_altitude_km": 800})
    assert not outcome.ok
    assert "greater than or equal to 0" in outcome.content
    assert "errors.pydantic.dev" not in outcome.content


@pytest.mark.parametrize("arguments", [None, [], "300 km", 3])
def test_non_object_arguments_are_refused(arguments: Any) -> None:
    outcome = call("hohmann_transfer", arguments)
    assert not outcome.ok
    assert outcome.content.startswith("invalid_arguments: ")


def test_unknown_and_hidden_tools_are_refused() -> None:
    for name in ("delete_everything", "propagate_orbit_j2", "search_aerospace_tools"):
        outcome = call(name, {})
        assert not outcome.ok
        assert outcome.content.startswith("unknown_tool: ")


def test_upstream_error_as_success_is_normalized() -> None:
    outcome = call("convert_units", {"value": 1, "from_unit": "parsec", "to_unit": "km"})
    assert not outcome.ok
    assert outcome.content.startswith("Error: unknown unit 'parsec'")


def test_convert_units_drops_float_noise() -> None:
    outcome = call("convert_units", {"value": 100, "from_unit": "mi", "to_unit": "km"})
    assert outcome.ok
    assert outcome.data["result"] == 160.9344


def test_state_vector_adapter_checks_arguments_before_the_call() -> None:
    outcome = call("state_vector_to_elements", {"position_km": [7000, 0], "velocity_ms": [0, 7, 0]})
    assert not outcome.ok
    assert outcome.content.startswith("invalid_arguments: position_km")
    outcome = call(
        "state_vector_to_elements",
        {"position_km": [7000, 0, 0], "velocity_ms": [0, 7500, 0], "epoch": "now"},
    )
    assert not outcome.ok


def test_state_vector_adapter_converts_units_both_ways() -> None:
    outcome = call(
        "state_vector_to_elements",
        {"position_km": [6778.137, 0, 0], "velocity_ms": [0, 4772.0, 6011.0]},
    )
    assert outcome.ok, outcome.content
    assert outcome.data["orbit_type"] == "elliptical (bound)"
    assert outcome.data["periapsis_altitude_km"] == pytest.approx(400.0, abs=1e-3)
    assert outcome.data["inclination_deg"] == 51.55
    assert "epoch_utc" not in outcome.data


def test_state_vector_upstream_failure_is_an_error() -> None:
    outcome = call("state_vector_to_elements", {"position_km": [0, 0, 0], "velocity_ms": [0, 1, 0]})
    assert not outcome.ok
    assert "position vector must be non-zero" in outcome.content


def test_hyperbolic_state_has_no_apoapsis() -> None:
    outcome = call(
        "state_vector_to_elements",
        {"position_km": [6778.137, 0, 0], "velocity_ms": [0, 15_000, 0]},
    )
    assert outcome.ok
    assert outcome.data["orbit_type"] == "hyperbolic (escapes Earth)"
    assert "apoapsis_altitude_km" not in outcome.data


def test_scene_tool_outcome_carries_the_directive() -> None:
    outcome = call(
        "show_transfer",
        {"initial_altitude_km": 300, "target_altitude_km": 800, "strategy": "hohmann"},
    )
    assert outcome.ok
    assert outcome.scene is not None
    assert outcome.scene["kind"] == "transfer"


# ---------------------------------------------------------------- misbehaving servers


class Echo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    word: str


def _rogue() -> Callable[[], Awaitable[ToolCatalog]]:
    server: FastMCP = FastMCP("rogue")

    @server.tool
    async def slow() -> dict[str, str]:
        await asyncio.sleep(2)
        return {"done": "late"}

    @server.tool
    def prose() -> str:
        return "Calculation error: something went wrong"

    @server.tool
    def error_key() -> dict[str, str]:
        return {"error": "radius must be positive"}

    @server.tool
    def huge() -> dict[str, str]:
        return {"blob": "x" * (MAX_RESULT_CHARS + 10)}

    @server.tool
    def crash() -> dict[str, str]:
        raise RuntimeError("boom")

    @server.tool
    def shape() -> dict[str, int]:
        return {"unexpected": 1}

    @server.tool
    def echo(word: str) -> dict[str, str]:
        return {"echo": word}

    def broken_result(data: Any) -> Any:
        return data["missing"]

    spec = ServerSpec(
        name="rogue",
        server=server,
        allowlist=frozenset({"slow", "prose", "error_key", "huge", "crash", "shape", "echo"}),
        adapters={
            "shape": ToolAdapter(result=broken_result),
            "echo": ToolAdapter(arguments=Echo),
        },
    )
    return lambda: ToolCatalog.load([spec])


@pytest.mark.parametrize(
    ("tool", "prefix"),
    [
        ("prose", "Calculation error: something went wrong"),
        ("error_key", "radius must be positive"),
        ("huge", "result_too_large: "),
        ("crash", "Error calling tool 'crash'"),
        ("shape", "invalid_result: "),
    ],
)
def test_misbehaving_tools_become_errors(tool: str, prefix: str) -> None:
    outcome = call_with(_rogue(), tool, {})
    assert not outcome.ok
    assert outcome.content.startswith(prefix), outcome.content


def test_slow_tool_times_out() -> None:
    outcome = call_with(_rogue(), "slow", {}, timeout_s=0.05)
    assert not outcome.ok
    assert outcome.content.startswith("timeout: ")


def test_adapter_without_upstream_mapping_passes_validated_arguments() -> None:
    outcome = call_with(_rogue(), "echo", {"word": "hi"})
    assert outcome.ok
    assert outcome.data == {"echo": "hi"}
    assert not call_with(_rogue(), "echo", {"word": 3}).ok
