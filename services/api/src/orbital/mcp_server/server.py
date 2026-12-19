"""orbital-mcp: ORBITAL's calculation and scene tools, served over MCP.

Every calculation goes through ``orbital.core.service``, the same boundary
the REST API uses, so the assistant and the UI report the same numbers,
errors and notices. The tools differ from the REST endpoints in three ways,
all meant for a language model:

- Orbits are given by **altitude in km**, the way people state them, so the
  model never converts altitude to radius in its head.
- Results are **rounded to the precision ORBITAL displays** (Δv to 0.1 m/s,
  times to the second, distances to the metre) and carry no drawing samples.
- Each result lists the **assumptions** behind it and any validity notices.

Scene tools (``show_orbit``, ``show_transfer``) compute nothing new: they
check a scenario and return a directive the web app can open in its 3D view.
"""

from __future__ import annotations

import math
from typing import Annotated, Any, Final, Literal

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from orbital.core import service
from orbital.core.constants import R_EARTH_M
from orbital.core.errors import DomainError
from orbital.core.model_card import model_card
from orbital.core.models import (
    BiEllipticRequest,
    BiEllipticSpec,
    BiEllipticSweepRequest,
    CircularOrbit,
    CompareRequest,
    HohmannRequest,
    HohmannSpec,
    ModelInfo,
    Notice,
    OrbitElements,
    OrbitPropertiesRequest,
    PlaneChangeRequest,
    PlaneChangeSpec,
    StrategyOutcome,
    TransferResult,
)

mcp: FastMCP = FastMCP(
    "orbital-mcp",
    instructions=(
        "Idealized orbital mechanics around Earth (two-body, impulsive burns). "
        "Orbits are given by altitude above Earth's equatorial radius, in km."
    ),
)

#: Tools whose successful result carries a ``scene`` directive for the 3D view.
SCENE_TOOLS: Final = frozenset({"show_orbit", "show_transfer"})

_READ_ONLY: Final = ToolAnnotations(
    read_only_hint=True, idempotent_hint=True, open_world_hint=False
)

StrategyName = Literal["hohmann", "plane_change_separate", "plane_change_combined", "bi_elliptic"]

STRATEGY_LABELS: Final[dict[str, str]] = {
    "hohmann": "Hohmann",
    "plane_change_separate": "Hohmann + separate plane change",
    "plane_change_combined": "Hohmann, plane change combined at apoapsis",
    "pure_plane_change": "Pure plane change (one burn)",
    "bi_elliptic": "Bi-elliptic",
}

# ---------------------------------------------------------------- parameters

Altitude = Annotated[
    float,
    Field(ge=0, description="Altitude above Earth's equatorial radius (6,378.137 km), in km."),
]
Inclination = Annotated[
    float, Field(ge=0, le=180, description="Inclination to the equator, in degrees (0-180).")
]
IntermediateAltitude = Annotated[
    float,
    Field(
        ge=0,
        description=(
            "Altitude of the bi-elliptic intermediate apoapsis r_b, in km: at least the higher "
            "orbit's altitude and inside Earth's sphere of influence (~918,000 km altitude)."
        ),
    ),
]
Angle360 = Annotated[float, Field(ge=0, lt=360)]

# ---------------------------------------------------------------- formatting


def _round(value: float, digits: int) -> float:
    rounded = round(value, digits)
    return 0.0 if rounded == 0 else rounded  # no "-0.0"


def _km(meters: float) -> float:
    return _round(meters / 1e3, 3)


def _altitude_km(radius_m: float) -> float:
    return _km(radius_m - R_EARTH_M)


def _radius_m(altitude_km: float) -> float:
    return R_EARTH_M + altitude_km * 1e3


def human_duration(seconds: float) -> str:
    """``18990`` → ``"5 h 16 min 30 s"``: exact to the second, for quoting."""
    total = round(seconds)
    days, rest = divmod(total, 86_400)
    hours, rest = divmod(rest, 3_600)
    minutes, secs = divmod(rest, 60)
    parts = [(days, "d"), (hours, "h"), (minutes, "min"), (secs, "s")]
    shown = [f"{value:,} {unit}" for value, unit in parts if value]
    return " ".join(shown) if shown else "0 s"


def _notices(notices: list[Notice]) -> list[dict[str, str]]:
    return [{"code": n.code, "severity": n.severity, "message": n.message} for n in notices]


def _strategy_label(result: TransferResult) -> str:
    if result.strategy == "plane_change":
        separate = result.plane_change_strategy == "separate"
        return STRATEGY_LABELS["plane_change_separate" if separate else "plane_change_combined"]
    return STRATEGY_LABELS[result.strategy]


def _transfer(result: TransferResult) -> dict[str, Any]:
    out: dict[str, Any] = {
        "strategy": _strategy_label(result),
        "delta_v_total_ms": _round(result.delta_v_total_ms, 1),
        "time_of_flight_s": round(result.time_of_flight_s),
        "time_of_flight": human_duration(result.time_of_flight_s),
    }
    if result.intermediate_radius_m is not None:
        out["intermediate_apoapsis_altitude_km"] = _altitude_km(result.intermediate_radius_m)
        out["intermediate_apoapsis_radius_km"] = _km(result.intermediate_radius_m)
    out["burns"] = [
        {
            "role": burn.role,
            "time_s": round(burn.time_s),
            "altitude_km": _altitude_km(burn.radius_m),
            "delta_v_ms": _round(burn.delta_v_ms, 1),
            "plane_change_deg": _round(burn.plane_change_deg, 2),
        }
        for burn in result.burns
    ]
    return out


def _with_model(out: dict[str, Any], model: ModelInfo) -> dict[str, Any]:
    out["notices"] = _notices(model.notices)
    out["assumptions"] = model.assumptions
    return out


def _orbit(altitude_km: float, inclination_deg: float) -> CircularOrbit:
    return CircularOrbit(radius_m=_radius_m(altitude_km), inclination_deg=inclination_deg)


def _domain(error: DomainError) -> ToolError:
    return ToolError(f"{error.code}: {error.message}")


# ---------------------------------------------------------------- transfers


@mcp.tool(annotations=_READ_ONLY)
def hohmann_transfer(
    initial_altitude_km: Altitude,
    target_altitude_km: Altitude,
    inclination_deg: Inclination = 0.0,
) -> dict[str, Any]:
    """Hohmann transfer between two coplanar circular Earth orbits.

    Returns the total Δv (m/s), the time of flight, each burn (when, where, how
    much), validity notices and the assumptions used. Both orbits share one
    inclination; for orbits in different planes use plane_change_transfer.
    """
    try:
        response = service.hohmann(
            HohmannRequest(
                initial=_orbit(initial_altitude_km, inclination_deg),
                target=_orbit(target_altitude_km, inclination_deg),
                include_trajectory=False,
            )
        )
    except DomainError as error:
        raise _domain(error) from error
    return _with_model(_transfer(response.result), response.model)


@mcp.tool(annotations=_READ_ONLY)
def plane_change_transfer(
    initial_altitude_km: Altitude,
    initial_inclination_deg: Inclination,
    target_altitude_km: Altitude,
    target_inclination_deg: Inclination,
    strategy: Annotated[
        Literal["separate", "combined_at_apoapsis"],
        Field(
            description=(
                "combined_at_apoapsis: rotate the plane during the burn at the transfer's "
                "apoapsis (usually cheapest). separate: a burn of its own on the larger orbit."
            )
        ),
    ] = "combined_at_apoapsis",
) -> dict[str, Any]:
    """Transfer between circular Earth orbits whose inclinations differ.

    A Hohmann-type transfer plus the plane change, either combined with the
    apoapsis burn or as a separate burn. With equal altitudes it is a single
    pure plane-change burn. Returns total Δv, time of flight, burns, notices
    and assumptions.
    """
    try:
        response = service.plane_change(
            PlaneChangeRequest(
                initial=_orbit(initial_altitude_km, initial_inclination_deg),
                target=_orbit(target_altitude_km, target_inclination_deg),
                strategy=strategy,
                include_trajectory=False,
            )
        )
    except DomainError as error:
        raise _domain(error) from error
    return _with_model(_transfer(response.result), response.model)


@mcp.tool(annotations=_READ_ONLY)
def bi_elliptic_transfer(
    initial_altitude_km: Altitude,
    target_altitude_km: Altitude,
    intermediate_apoapsis_altitude_km: IntermediateAltitude,
    initial_inclination_deg: Inclination = 0.0,
    target_inclination_deg: Inclination = 0.0,
) -> dict[str, Any]:
    """Bi-elliptic transfer: two half-ellipses through a far intermediate apoapsis r_b.

    Any plane change is done at r_b, where the orbit is slowest. Returns total
    Δv, time of flight, burns, notices (including a comparison with the
    cheapest two-impulse transfer) and assumptions.
    """
    try:
        response = service.bi_elliptic(
            BiEllipticRequest(
                initial=_orbit(initial_altitude_km, initial_inclination_deg),
                target=_orbit(target_altitude_km, target_inclination_deg),
                intermediate_radius_m=_radius_m(intermediate_apoapsis_altitude_km),
                include_trajectory=False,
            )
        )
    except DomainError as error:
        raise _domain(error) from error
    return _with_model(_transfer(response.result), response.model)


def _specs(
    coplanar: bool, intermediate_altitude_km: float | None
) -> list[HohmannSpec | BiEllipticSpec | PlaneChangeSpec]:
    specs: list[HohmannSpec | BiEllipticSpec | PlaneChangeSpec] = []
    if coplanar:
        specs.append(HohmannSpec(kind="hohmann", key="hohmann"))
    else:
        specs.append(
            PlaneChangeSpec(kind="plane_change", key="plane_change_separate", strategy="separate")
        )
        specs.append(
            PlaneChangeSpec(
                kind="plane_change", key="plane_change_combined", strategy="combined_at_apoapsis"
            )
        )
    if intermediate_altitude_km is not None:
        specs.append(
            BiEllipticSpec(
                kind="bi_elliptic",
                key="bi_elliptic",
                intermediate_radius_m=_radius_m(intermediate_altitude_km),
            )
        )
    return specs


def _outcome(outcome: StrategyOutcome) -> dict[str, Any]:
    if outcome.result is None:
        message = outcome.error.message if outcome.error else "Not computed."
        code = outcome.error.code if outcome.error else "not_computed"
        return {
            "key": outcome.key,
            "strategy": STRATEGY_LABELS[outcome.key],
            "error": f"{code}: {message}",
        }
    out = {"key": outcome.key, **_transfer(outcome.result)}
    out["notices"] = _notices(outcome.notices)
    return out


@mcp.tool(annotations=_READ_ONLY)
def compare_transfers(
    initial_altitude_km: Altitude,
    target_altitude_km: Altitude,
    initial_inclination_deg: Inclination = 0.0,
    target_inclination_deg: Inclination = 0.0,
    intermediate_apoapsis_altitude_km: Annotated[
        IntermediateAltitude | None,
        Field(description="Include a bi-elliptic transfer through this r_b altitude (km)."),
    ] = None,
) -> dict[str, Any]:
    """Compare transfer strategies between two circular Earth orbits, side by side.

    Coplanar orbits get Hohmann; orbits in different planes get both plane-change
    strategies (separate and combined at apoapsis). Give
    intermediate_apoapsis_altitude_km to add a bi-elliptic transfer. Returns each
    strategy's Δv, time of flight and burns, how much more Δv and time each needs
    than the best, which one needs the least Δv and which is fastest, plus
    notices and assumptions.
    """
    coplanar = math.isclose(initial_inclination_deg, target_inclination_deg, abs_tol=1e-9)
    try:
        response = service.compare(
            CompareRequest(
                initial=_orbit(initial_altitude_km, initial_inclination_deg),
                target=_orbit(target_altitude_km, target_inclination_deg),
                strategies=_specs(coplanar, intermediate_apoapsis_altitude_km),
                include_trajectory=False,
            )
        )
    except DomainError as error:
        raise _domain(error) from error
    computed = [o.result for o in response.outcomes if o.result is not None]
    outcomes = [_outcome(o) for o in response.outcomes]
    if computed:
        # Differences from the best, so the answer never needs mental arithmetic.
        best_dv = min(r.delta_v_total_ms for r in computed)
        best_tof = min(r.time_of_flight_s for r in computed)
        for raw, shown in zip(response.outcomes, outcomes, strict=True):
            if raw.result is not None:
                shown["delta_v_above_lowest_ms"] = _round(raw.result.delta_v_total_ms - best_dv, 1)
                shown["time_above_shortest_s"] = round(raw.result.time_of_flight_s - best_tof)
    out: dict[str, Any] = {
        "outcomes": outcomes,
        "lowest_delta_v": response.lowest_delta_v_key,
        "shortest_time": response.shortest_time_key,
    }
    if intermediate_apoapsis_altitude_km is None:
        out["bi_elliptic"] = (
            "Not included: give intermediate_apoapsis_altitude_km, or call bi_elliptic_sweep "
            "to see how Δv depends on r_b."
        )
    return _with_model(out, response.model)


@mcp.tool(annotations=_READ_ONLY)
def bi_elliptic_sweep(
    initial_altitude_km: Altitude,
    target_altitude_km: Altitude,
    initial_inclination_deg: Inclination = 0.0,
    target_inclination_deg: Inclination = 0.0,
    points: Annotated[int, Field(ge=8, le=64, description="Number of r_b values.")] = 24,
) -> dict[str, Any]:
    """How a bi-elliptic transfer's Δv and flight time change with r_b.

    Samples r_b log-spaced from the higher orbit out to the edge of Earth's
    sphere of influence and compares each with the cheapest two-impulse
    transfer (the baseline); a sample counts as cheaper when it saves more than
    0.5 m/s. Use it to answer whether, and from which sampled r_b on, a
    bi-elliptic transfer beats Hohmann. Values between samples are not computed.
    """
    try:
        response = service.bi_elliptic_sweep(
            BiEllipticSweepRequest(
                initial=_orbit(initial_altitude_km, initial_inclination_deg),
                target=_orbit(target_altitude_km, target_inclination_deg),
                points=points,
            )
        )
    except DomainError as error:
        raise _domain(error) from error
    baseline = response.baseline

    def point(p: Any) -> dict[str, Any]:
        return {
            "intermediate_apoapsis_altitude_km": _altitude_km(p.intermediate_radius_m),
            "delta_v_total_ms": _round(p.delta_v_total_ms, 1),
            "time_of_flight_s": round(p.time_of_flight_s),
            # Differences under 0.5 m/s are rounding noise (r_b = r2 is Hohmann).
            "cheaper_than_baseline": (
                p.delta_v_total_ms < baseline.delta_v_total_ms - service.NEGLIGIBLE_DV_MS
            ),
        }

    samples = [point(p) for p in response.points]
    first_cheaper = next((s for s in samples if s["cheaper_than_baseline"]), None)
    out: dict[str, Any] = {
        "baseline": {
            "strategy": STRATEGY_LABELS[
                "plane_change_combined"
                if baseline.strategy == "plane_change"
                else baseline.strategy
            ],
            "delta_v_total_ms": _round(baseline.delta_v_total_ms, 1),
            "time_of_flight_s": round(baseline.time_of_flight_s),
            "time_of_flight": human_duration(baseline.time_of_flight_s),
        },
        "lowest_delta_v": {
            **point(response.lowest_delta_v),
            "time_of_flight": human_duration(response.lowest_delta_v.time_of_flight_s),
        },
        "first_cheaper_sample": first_cheaper,
        "samples": samples,
    }
    return _with_model(out, response.model)


# ---------------------------------------------------------------- orbits


def _elements(
    periapsis_altitude_km: float,
    apoapsis_altitude_km: float,
    inclination_deg: float,
    raan_deg: float,
    arg_periapsis_deg: float,
) -> OrbitElements:
    if apoapsis_altitude_km < periapsis_altitude_km:
        raise ToolError(
            "invalid_apsides: apoapsis_altitude_km must be at least periapsis_altitude_km."
        )
    rp, ra = _radius_m(periapsis_altitude_km), _radius_m(apoapsis_altitude_km)
    return OrbitElements(
        semi_major_axis_m=(rp + ra) / 2,
        eccentricity=(ra - rp) / (ra + rp),
        inclination_deg=inclination_deg,
        raan_deg=raan_deg,
        arg_periapsis_deg=arg_periapsis_deg,
    )


Periapsis = Annotated[float, Field(ge=0, description="Periapsis (perigee) altitude, km.")]
Apoapsis = Annotated[
    float,
    Field(ge=0, description="Apoapsis (apogee) altitude, km; equal to periapsis if circular."),
]


@mcp.tool(annotations=_READ_ONLY)
def orbit_properties(
    periapsis_altitude_km: Periapsis,
    apoapsis_altitude_km: Apoapsis,
    inclination_deg: Inclination = 0.0,
    raan_deg: Annotated[Angle360, Field(description="RAAN, degrees.")] = 0.0,
    arg_periapsis_deg: Annotated[Angle360, Field(description="Argument of periapsis, deg.")] = 0.0,
    true_anomaly_deg: Annotated[
        float,
        Field(ge=0, lt=360, description="Where on the orbit to report the state, degrees."),
    ] = 0.0,
) -> dict[str, Any]:
    """Properties of an Earth orbit given by its periapsis and apoapsis altitudes.

    Returns the semi-major axis, eccentricity, period, speeds at periapsis and
    apoapsis, specific energy and the state (altitude, speed, flight-path angle,
    ECI position and velocity) at the given true anomaly, with notices and
    assumptions.
    """
    elements = _elements(
        periapsis_altitude_km, apoapsis_altitude_km, inclination_deg, raan_deg, arg_periapsis_deg
    )
    try:
        response = service.orbit_properties(
            OrbitPropertiesRequest(elements=elements, true_anomaly_deg=true_anomaly_deg)
        )
    except DomainError as error:
        raise _domain(error) from error
    r, s = response.result, response.result.state
    out: dict[str, Any] = {
        "semi_major_axis_km": _km(elements.semi_major_axis_m),
        "eccentricity": _round(elements.eccentricity, 6),
        "periapsis_altitude_km": _km(r.periapsis_altitude_m),
        "apoapsis_altitude_km": _km(r.apoapsis_altitude_m),
        "period_s": round(r.period_s),
        "period": human_duration(r.period_s),
        "periapsis_speed_ms": _round(r.periapsis_speed_ms, 1),
        "apoapsis_speed_ms": _round(r.apoapsis_speed_ms, 1),
        "specific_energy_mj_kg": _round(r.specific_energy_j_kg / 1e6, 3),
        "state": {
            "true_anomaly_deg": _round(s.true_anomaly_deg, 2),
            "altitude_km": _km(s.altitude_m),
            "speed_ms": _round(s.speed_ms, 1),
            "flight_path_angle_deg": _round(s.flight_path_angle_deg, 2),
            "time_since_periapsis_s": round(s.time_since_periapsis_s),
            "position_km": [_km(x) for x in s.position_m],
            "velocity_ms": [_round(v, 1) for v in s.velocity_ms],
            "frame": "ECI",
        },
    }
    return _with_model(out, response.model)


@mcp.tool(annotations=_READ_ONLY)
def get_model_card() -> dict[str, Any]:
    """ORBITAL's model card: constants, what each calculation assumes and leaves
    out, and the validity limits (errors and warnings) with their thresholds."""
    return model_card().model_dump(mode="json")


# ---------------------------------------------------------------- scene


@mcp.tool(annotations=_READ_ONLY)
def show_orbit(
    periapsis_altitude_km: Periapsis,
    apoapsis_altitude_km: Apoapsis,
    inclination_deg: Inclination = 0.0,
    raan_deg: Annotated[Angle360, Field(description="RAAN, degrees.")] = 0.0,
    arg_periapsis_deg: Annotated[Angle360, Field(description="Argument of periapsis, deg.")] = 0.0,
) -> dict[str, Any]:
    """Offer an orbit for the user to view in ORBITAL's 3D orbit viewer.

    Checks the orbit and returns a directive; the user opens it from the chat
    with one click. It computes nothing: use orbit_properties for numbers.
    """
    elements = _elements(
        periapsis_altitude_km, apoapsis_altitude_km, inclination_deg, raan_deg, arg_periapsis_deg
    )
    try:
        service.orbit_properties(OrbitPropertiesRequest(elements=elements))
    except DomainError as error:
        raise _domain(error) from error
    return {
        "scene": {
            "kind": "orbit",
            "periapsis_altitude_km": periapsis_altitude_km,
            "apoapsis_altitude_km": apoapsis_altitude_km,
            "inclination_deg": inclination_deg,
            "raan_deg": raan_deg,
            "arg_periapsis_deg": arg_periapsis_deg,
        },
        "status": "Ready: the user can open this orbit in the 3D view from the chat.",
    }


@mcp.tool(annotations=_READ_ONLY)
def show_transfer(
    initial_altitude_km: Altitude,
    target_altitude_km: Altitude,
    strategy: Annotated[
        StrategyName,
        Field(description="The strategy to highlight. plane_change_* need different inclinations."),
    ],
    initial_inclination_deg: Inclination = 0.0,
    target_inclination_deg: Inclination = 0.0,
    intermediate_apoapsis_altitude_km: Annotated[
        IntermediateAltitude | None, Field(description="Required for bi_elliptic.")
    ] = None,
) -> dict[str, Any]:
    """Offer a transfer for the user to view in ORBITAL's transfer workbench.

    Checks that the strategy applies and returns a directive; the user opens it
    from the chat with one click, and the workbench shows the 3D animation and
    all strategies side by side. It returns no numbers: use the calculation
    tools for those.
    """
    if strategy == "bi_elliptic" and intermediate_apoapsis_altitude_km is None:
        raise ToolError(
            "missing_intermediate: bi_elliptic needs intermediate_apoapsis_altitude_km."
        )
    spec: HohmannSpec | BiEllipticSpec | PlaneChangeSpec
    if strategy == "hohmann":
        spec = HohmannSpec(kind="hohmann", key=strategy)
    elif strategy == "bi_elliptic":
        assert intermediate_apoapsis_altitude_km is not None
        spec = BiEllipticSpec(
            kind="bi_elliptic",
            key=strategy,
            intermediate_radius_m=_radius_m(intermediate_apoapsis_altitude_km),
        )
    else:
        spec = PlaneChangeSpec(
            kind="plane_change",
            key=strategy,
            strategy="separate" if strategy == "plane_change_separate" else "combined_at_apoapsis",
        )
    try:
        response = service.compare(
            CompareRequest(
                initial=_orbit(initial_altitude_km, initial_inclination_deg),
                target=_orbit(target_altitude_km, target_inclination_deg),
                strategies=[spec],
                include_trajectory=False,
            )
        )
    except DomainError as error:
        raise _domain(error) from error
    failure = response.outcomes[0].error
    if failure is not None:
        raise ToolError(f"{failure.code}: {failure.message}")
    return {
        "scene": {
            "kind": "transfer",
            "initial_altitude_km": initial_altitude_km,
            "initial_inclination_deg": initial_inclination_deg,
            "target_altitude_km": target_altitude_km,
            "target_inclination_deg": target_inclination_deg,
            "strategy": strategy,
            "intermediate_apoapsis_altitude_km": intermediate_apoapsis_altitude_km,
        },
        "status": "Ready: the user can open this transfer in the 3D workbench from the chat.",
    }
