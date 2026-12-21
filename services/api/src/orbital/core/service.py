"""From request models to responses: guards, physics, trajectories, assumptions.

This is the boundary the REST API uses now and ORBITAL's MCP tools use from
M4, so both report the same numbers, errors and notices.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from aerospace_mcp.integrations import orbits as _aerospace_orbits

from orbital.core import maneuvers
from orbital.core.constants import EARTH_SOI_M, R_EARTH_M
from orbital.core.errors import DomainError
from orbital.core.kepler import Conic, Polyline, circular_speed, sample_arc, wrap_two_pi
from orbital.core.maneuvers import TransferPlan, same_inclination, same_radius
from orbital.core.model_card import (
    BI_ELLIPTIC_ASSUMPTIONS,
    COMPARE_ASSUMPTIONS,
    HOHMANN_ASSUMPTIONS,
    ORBIT_ASSUMPTIONS,
    PLANE_CHANGE_ASSUMPTIONS,
    PROPELLANT_ASSUMPTIONS,
    PURE_PLANE_CHANGE_ASSUMPTIONS,
    model_info,
)
from orbital.core.models import (
    BiEllipticRequest,
    BiEllipticSpec,
    BiEllipticSweepRequest,
    BiEllipticSweepResponse,
    BurnOut,
    BurnPropellantOut,
    CircularOrbit,
    CoastOut,
    CompareRequest,
    CompareResponse,
    ConicElements,
    ErrorOut,
    HohmannRequest,
    HohmannSpec,
    Notice,
    OrbitProperties,
    OrbitPropertiesRequest,
    OrbitPropertiesResponse,
    OrbitSampleRequest,
    OrbitSampleResponse,
    OrbitState,
    PlaneChangeRequest,
    PlaneChangeSpec,
    PolylineOut,
    PropellantRequest,
    PropellantResponse,
    PropellantResult,
    ReferenceOrbits,
    StrategyOutcome,
    SweepBaseline,
    SweepPoint,
    TransferResponse,
    TransferResult,
    TransferTrajectory,
)
from orbital.core.propellant import ELECTRIC_ISP_S, STAGE_FRACTION_LIMIT, budget
from orbital.core.validity import km, range_notices, require_conic, require_radius

#: Direction change allowed between drawing samples of transfers and orbits.
TRANSFER_MAX_TURN_RAD = math.radians(2.0)
#: Δv differences below this are reported as "about the same".
NEGLIGIBLE_DV_MS = 0.5


# ---------------------------------------------------------------- formatting


def duration(seconds: float) -> str:
    """Human-readable duration for notices: minutes, hours or days."""
    if seconds < 2 * 3600:
        return f"{seconds / 60:,.0f} min"
    if seconds < 48 * 3600:
        return f"{seconds / 3600:,.1f} h"
    return f"{seconds / 86400:,.1f} days"


def _polyline_out(polyline: Polyline, time_offset_s: float = 0.0) -> PolylineOut:
    return PolylineOut(
        t_s=[round(t + time_offset_s, 3) for t in polyline.t_s],
        positions_m=[(round(x, 3), round(y, 3), round(z, 3)) for x, y, z in polyline.positions_m],
    )


def _elements_out(conic: Conic) -> ConicElements:
    return ConicElements(
        semi_major_axis_m=conic.semi_major_axis_m,
        eccentricity=conic.eccentricity,
        inclination_deg=math.degrees(conic.inclination_rad),
        raan_deg=math.degrees(conic.raan_rad),
        arg_periapsis_deg=math.degrees(conic.arg_periapsis_rad),
    )


def _full_circle(conic: Conic) -> PolylineOut:
    return _polyline_out(sample_arc(conic, 0.0, 2.0 * math.pi, TRANSFER_MAX_TURN_RAD))


def _transfer_result(plan: TransferPlan, rb_m: float | None) -> TransferResult:
    return TransferResult(
        strategy=plan.strategy,
        plane_change_strategy=plan.plane_change_strategy,
        intermediate_radius_m=rb_m,
        delta_v_total_ms=plan.delta_v_total_ms,
        time_of_flight_s=plan.time_of_flight_s,
        burns=[
            BurnOut(
                role=burn.role,
                time_s=burn.time_s,
                argument_of_latitude_deg=math.degrees(wrap_two_pi(burn.latitude_arg_rad)),
                radius_m=burn.radius_m,
                delta_v_ms=burn.delta_v_ms,
                plane_change_deg=math.degrees(burn.plane_change_rad),
                position_m=burn.position_m(),
                delta_v_vector_ms=burn.delta_v_vector_ms(),
            )
            for burn in plan.burns
        ],
        coasts=[
            CoastOut(
                start_time_s=coast.start_time_s,
                duration_s=coast.duration_s,
                elements=_elements_out(coast.conic),
            )
            for coast in plan.coasts
        ],
    )


def _transfer_arcs(plan: TransferPlan) -> list[PolylineOut]:
    return [
        _polyline_out(
            sample_arc(
                coast.conic,
                coast.start_latitude_arg_rad,
                coast.end_latitude_arg_rad,
                TRANSFER_MAX_TURN_RAD,
            ),
            time_offset_s=coast.start_time_s,
        )
        for coast in plan.coasts
    ]


# ---------------------------------------------------------------- shared checks


@dataclass(frozen=True, slots=True)
class _Orbits:
    r1_m: float
    r2_m: float
    i1_rad: float
    i2_rad: float
    raan_rad: float

    @property
    def same_radius(self) -> bool:
        return same_radius(self.r1_m, self.r2_m)

    @property
    def coplanar(self) -> bool:
        return same_inclination(self.i1_rad, self.i2_rad)


def _orbits(initial: CircularOrbit, target: CircularOrbit, raan_deg: float) -> _Orbits:
    require_radius(initial.radius_m, ("initial", "radius_m"), "initial orbit radius")
    require_radius(target.radius_m, ("target", "radius_m"), "target orbit radius")
    return _Orbits(
        initial.radius_m,
        target.radius_m,
        math.radians(initial.inclination_deg),
        math.radians(target.inclination_deg),
        math.radians(raan_deg),
    )


def _no_transfer() -> DomainError:
    return DomainError(
        "no_transfer_needed",
        "The initial and target orbits are the same (equal radius and inclination): "
        "there is nothing to transfer.",
        ("target", "radius_m"),
    )


# ---------------------------------------------------------------- planners


def _plan_hohmann(o: _Orbits) -> TransferPlan:
    if not o.coplanar:
        raise DomainError(
            "orbits_not_coplanar",
            f"The inclinations differ ({math.degrees(o.i1_rad):g}° and "
            f"{math.degrees(o.i2_rad):g}°). A Hohmann transfer stays in one plane; use the "
            "plane-change maneuver to include the inclination change.",
            ("target", "inclination_deg"),
        )
    if o.same_radius:
        raise _no_transfer()
    return maneuvers.hohmann(o.r1_m, o.r2_m, o.i1_rad, o.raan_rad)


def _plan_plane_change(o: _Orbits, strategy: maneuvers.PlaneChangeStrategy) -> TransferPlan:
    if o.coplanar:
        raise DomainError(
            "no_plane_change",
            f"Both orbits have an inclination of {math.degrees(o.i1_rad):g}°, so there is no "
            "plane change; use the Hohmann transfer.",
            ("target", "inclination_deg"),
        )
    if o.same_radius:
        return maneuvers.pure_plane_change(o.r1_m, o.i1_rad, o.i2_rad, o.raan_rad)
    return maneuvers.hohmann_with_plane_change(
        o.r1_m, o.r2_m, o.i1_rad, o.i2_rad, o.raan_rad, strategy
    )


def _plan_bi_elliptic(o: _Orbits, rb_m: float, rb_loc: tuple[str | int, ...]) -> TransferPlan:
    require_radius(rb_m, rb_loc, "intermediate radius r_b")
    larger = max(o.r1_m, o.r2_m)
    if rb_m < larger and not same_radius(rb_m, larger):
        raise DomainError(
            "intermediate_radius_too_small",
            f"r_b ({km(rb_m)}) must be at least the larger orbit radius ({km(larger)}): "
            "the transfer climbs to r_b before it reaches the target.",
            rb_loc,
        )
    if o.same_radius and o.coplanar:
        raise _no_transfer()
    return maneuvers.bi_elliptic(o.r1_m, o.r2_m, max(rb_m, larger), o.i1_rad, o.i2_rad, o.raan_rad)


def _assumptions(plan: TransferPlan) -> tuple[str, ...]:
    if plan.strategy == "hohmann":
        return HOHMANN_ASSUMPTIONS
    if plan.strategy == "bi_elliptic":
        return BI_ELLIPTIC_ASSUMPTIONS
    if plan.strategy == "pure_plane_change":
        return PURE_PLANE_CHANGE_ASSUMPTIONS
    return PLANE_CHANGE_ASSUMPTIONS[plan.plane_change_strategy or "combined_at_apoapsis"]


# ---------------------------------------------------------------- notices

_BASELINE_NAME = {
    "hohmann": "a Hohmann transfer",
    "plane_change": "a Hohmann transfer with the plane change combined at apoapsis",
    "pure_plane_change": "a single plane-change burn",
}


def _bi_elliptic_comparison(plan: TransferPlan, baseline: TransferPlan) -> Notice:
    difference = plan.delta_v_total_ms - baseline.delta_v_total_ms
    name = _BASELINE_NAME[baseline.strategy]
    times = f"{duration(plan.time_of_flight_s)} instead of {duration(baseline.time_of_flight_s)}"
    if abs(difference) < NEGLIGIBLE_DV_MS:
        message = f"This bi-elliptic transfer needs about the same Δv as {name}, but takes {times}."
    elif difference > 0:
        message = (
            f"This bi-elliptic transfer needs {difference:,.0f} m/s more than {name}, and takes "
            f"{times}."
        )
    else:
        message = (
            f"This bi-elliptic transfer saves {-difference:,.0f} m/s over {name}, but takes "
            f"{times}."
        )
    return Notice(code="bi_elliptic_comparison", severity="info", message=message)


def _bi_elliptic_hint(o: _Orbits, baseline: TransferPlan) -> Notice | None:
    """Would a bi-elliptic transfer inside Earth's sphere of influence beat ``baseline``,
    the cheapest two-impulse transfer?"""
    rb_m = EARTH_SOI_M
    if rb_m <= max(o.r1_m, o.r2_m):
        return None
    alternative = maneuvers.bi_elliptic(o.r1_m, o.r2_m, rb_m, o.i1_rad, o.i2_rad, o.raan_rad)
    saving = baseline.delta_v_total_ms - alternative.delta_v_total_ms
    if saving < NEGLIGIBLE_DV_MS:
        return None
    return Notice(
        code="bi_elliptic_cheaper_available",
        severity="info",
        message=(
            f"A bi-elliptic transfer through r_b = {km(rb_m)} (the edge of Earth's sphere of "
            f"influence) would need {saving:,.0f} m/s less than "
            f"{_BASELINE_NAME[baseline.strategy]}, but takes "
            f"{duration(alternative.time_of_flight_s)} instead of "
            f"{duration(baseline.time_of_flight_s)}, and that far out the Sun's gravity matters "
            "(not modeled)."
        ),
    )


def _combined_saving(plan: TransferPlan, o: _Orbits) -> Notice | None:
    if plan.plane_change_strategy != "separate":
        return None
    combined = maneuvers.hohmann_with_plane_change(
        o.r1_m, o.r2_m, o.i1_rad, o.i2_rad, o.raan_rad, "combined_at_apoapsis"
    )
    saving = plan.delta_v_total_ms - combined.delta_v_total_ms
    return Notice(
        code="combined_plane_change_cheaper",
        severity="info",
        message=f"Combining the plane change with the apoapsis burn would save {saving:,.0f} m/s.",
    )


def _strategy_notices(plan: TransferPlan, o: _Orbits) -> list[Notice]:
    notices: list[Notice] = []
    baseline = maneuvers.best_two_impulse(o.r1_m, o.r2_m, o.i1_rad, o.i2_rad, o.raan_rad)
    if plan.strategy == "bi_elliptic":
        notices.append(_bi_elliptic_comparison(plan, baseline))
    else:
        hint = _bi_elliptic_hint(o, baseline)
        if hint is not None:
            notices.append(hint)
    combined = _combined_saving(plan, o)
    if combined is not None:
        notices.append(combined)
    return notices


def _radius_range(o: _Orbits, rb_m: float | None) -> tuple[float, float]:
    radii = [o.r1_m, o.r2_m] if rb_m is None else [o.r1_m, o.r2_m, rb_m]
    return min(radii), max(radii)


def _transfer_response(
    plan: TransferPlan, o: _Orbits, rb_m: float | None, include_trajectory: bool
) -> TransferResponse:
    notices = range_notices(*_radius_range(o, rb_m)) + _strategy_notices(plan, o)
    trajectory = None
    if include_trajectory:
        trajectory = TransferTrajectory(
            initial_orbit=_full_circle(plan.initial),
            target_orbit=_full_circle(plan.target),
            transfer_arcs=_transfer_arcs(plan),
        )
    return TransferResponse(
        result=_transfer_result(plan, rb_m),
        trajectory=trajectory,
        model=model_info(_assumptions(plan), notices),
    )


# ---------------------------------------------------------------- endpoints


def hohmann(request: HohmannRequest) -> TransferResponse:
    o = _orbits(request.initial, request.target, request.raan_deg)
    return _transfer_response(_plan_hohmann(o), o, None, request.include_trajectory)


def bi_elliptic(request: BiEllipticRequest) -> TransferResponse:
    o = _orbits(request.initial, request.target, request.raan_deg)
    plan = _plan_bi_elliptic(o, request.intermediate_radius_m, ("intermediate_radius_m",))
    rb_m = plan.burns[1].radius_m
    return _transfer_response(plan, o, rb_m, request.include_trajectory)


def plane_change(request: PlaneChangeRequest) -> TransferResponse:
    o = _orbits(request.initial, request.target, request.raan_deg)
    plan = _plan_plane_change(o, request.strategy)
    return _transfer_response(plan, o, None, request.include_trajectory)


def compare(request: CompareRequest) -> CompareResponse:
    o = _orbits(request.initial, request.target, request.raan_deg)
    shared = range_notices(*_radius_range(o, None))
    shared_codes = {n.code for n in shared}
    outcomes: list[StrategyOutcome] = []
    for index, (key, spec) in enumerate(
        zip(request.resolved_keys(), request.strategies, strict=True)
    ):
        try:
            rb_m: float | None = None
            if isinstance(spec, HohmannSpec):
                plan = _plan_hohmann(o)
            elif isinstance(spec, BiEllipticSpec):
                plan = _plan_bi_elliptic(
                    o, spec.intermediate_radius_m, ("strategies", index, "intermediate_radius_m")
                )
                rb_m = plan.burns[1].radius_m
            else:
                assert isinstance(spec, PlaneChangeSpec)
                plan = _plan_plane_change(o, spec.strategy)
        except DomainError as error:
            outcomes.append(
                StrategyOutcome(
                    key=key,
                    kind=spec.kind,
                    error=ErrorOut(code=error.code, message=error.message, loc=list(error.loc)),
                )
            )
            continue
        notices = [n for n in range_notices(*_radius_range(o, rb_m)) if n.code not in shared_codes]
        outcomes.append(
            StrategyOutcome(
                key=key,
                kind=spec.kind,
                result=_transfer_result(plan, rb_m),
                transfer_arcs=_transfer_arcs(plan) if request.include_trajectory else None,
                notices=notices + _strategy_notices(plan, o),
            )
        )

    computed = [x for x in outcomes if x.result is not None]
    lowest = min(
        computed, key=lambda x: x.result.delta_v_total_ms if x.result else 0.0, default=None
    )
    fastest = min(
        computed, key=lambda x: x.result.time_of_flight_s if x.result else 0.0, default=None
    )
    reference = None
    if request.include_trajectory:
        reference = ReferenceOrbits(
            initial_orbit=_full_circle(Conic.circular(o.r1_m, o.i1_rad, o.raan_rad)),
            target_orbit=_full_circle(Conic.circular(o.r2_m, o.i2_rad, o.raan_rad)),
        )
    return CompareResponse(
        outcomes=outcomes,
        lowest_delta_v_key=lowest.key if lowest else None,
        shortest_time_key=fastest.key if fastest else None,
        reference_orbits=reference,
        model=model_info(COMPARE_ASSUMPTIONS, shared),
    )


def bi_elliptic_sweep(request: BiEllipticSweepRequest) -> BiEllipticSweepResponse:
    o = _orbits(request.initial, request.target, 0.0)
    if o.same_radius and o.coplanar:
        raise _no_transfer()
    rb_min, rb_max = max(o.r1_m, o.r2_m), EARTH_SOI_M
    if rb_max / rb_min < 1.001:
        raise DomainError(
            "no_sweep_range",
            "The larger orbit already reaches Earth's sphere of influence: there is no room "
            "for an intermediate apoapsis r_b.",
            ("target", "radius_m"),
        )
    steps = request.points - 1
    points: list[SweepPoint] = []
    for k in range(request.points):
        rb_m = rb_max if k == steps else rb_min * (rb_max / rb_min) ** (k / steps)
        plan = maneuvers.bi_elliptic(o.r1_m, o.r2_m, rb_m, o.i1_rad, o.i2_rad, o.raan_rad)
        points.append(
            SweepPoint(
                intermediate_radius_m=rb_m,
                delta_v_total_ms=plan.delta_v_total_ms,
                time_of_flight_s=plan.time_of_flight_s,
            )
        )
    baseline = maneuvers.best_two_impulse(o.r1_m, o.r2_m, o.i1_rad, o.i2_rad, o.raan_rad)
    assert baseline.strategy != "bi_elliptic"
    return BiEllipticSweepResponse(
        baseline=SweepBaseline(
            strategy=baseline.strategy,
            delta_v_total_ms=baseline.delta_v_total_ms,
            time_of_flight_s=baseline.time_of_flight_s,
        ),
        points=points,
        lowest_delta_v=min(points, key=lambda p: p.delta_v_total_ms),
        model=model_info(BI_ELLIPTIC_ASSUMPTIONS, range_notices(min(o.r1_m, o.r2_m), rb_max)),
    )


def _conic(request_elements: OrbitPropertiesRequest | OrbitSampleRequest) -> Conic:
    el = request_elements.elements
    require_conic(el.semi_major_axis_m, el.eccentricity, ("elements", "semi_major_axis_m"))
    return Conic(
        el.semi_major_axis_m,
        el.eccentricity,
        math.radians(el.inclination_deg),
        math.radians(el.raan_deg),
        math.radians(el.arg_periapsis_deg),
    )


def orbit_properties(request: OrbitPropertiesRequest) -> OrbitPropertiesResponse:
    conic = _conic(request)
    el = request.elements
    # Period, energy and angular momentum from aerospace-mcp (its apoapsis_m and
    # periapsis_m are altitudes; radii are computed here, unambiguously).
    reference = _aerospace_orbits.calculate_orbit_properties(
        _aerospace_orbits.OrbitElements(
            semi_major_axis_m=el.semi_major_axis_m,
            eccentricity=el.eccentricity,
            inclination_deg=el.inclination_deg,
            raan_deg=el.raan_deg,
            arg_periapsis_deg=el.arg_periapsis_deg,
            true_anomaly_deg=request.true_anomaly_deg,
            epoch_utc="2000-01-01T12:00:00Z",
        )
    )
    nu = math.radians(request.true_anomaly_deg)
    position, velocity = conic.state_at(nu)
    radius = conic.radius_at(nu)
    speed = math.sqrt(sum(v * v for v in velocity))
    rp, ra = conic.periapsis_radius_m, conic.apoapsis_radius_m
    result = OrbitProperties(
        period_s=float(reference.period_s),
        mean_motion_rad_s=conic.mean_motion_rad_s,
        periapsis_radius_m=rp,
        apoapsis_radius_m=ra,
        periapsis_altitude_m=rp - R_EARTH_M,
        apoapsis_altitude_m=ra - R_EARTH_M,
        periapsis_speed_ms=math.sqrt(circular_speed(rp) ** 2 * (1.0 + el.eccentricity)),
        apoapsis_speed_ms=math.sqrt(circular_speed(ra) ** 2 * (1.0 - el.eccentricity)),
        specific_energy_j_kg=float(reference.energy_j_kg),
        specific_angular_momentum_m2_s=float(reference.angular_momentum_m2s),
        state=OrbitState(
            true_anomaly_deg=request.true_anomaly_deg,
            position_m=position,
            velocity_ms=velocity,
            radius_m=radius,
            altitude_m=radius - R_EARTH_M,
            speed_ms=speed,
            flight_path_angle_deg=math.degrees(conic.flight_path_angle_rad(nu)),
            time_since_periapsis_s=conic.time_since_periapsis_s(nu),
        ),
    )
    return OrbitPropertiesResponse(
        result=result, model=model_info(ORBIT_ASSUMPTIONS, range_notices(rp, ra))
    )


def orbit_sample(request: OrbitSampleRequest) -> OrbitSampleResponse:
    conic = _conic(request)
    start = conic.arg_periapsis_rad  # u = ω is the periapsis
    polyline = sample_arc(conic, start, start + 2.0 * math.pi, math.radians(request.max_turn_deg))
    return OrbitSampleResponse(
        period_s=conic.period_s,
        polyline=_polyline_out(polyline),
        model=model_info(
            ORBIT_ASSUMPTIONS, range_notices(conic.periapsis_radius_m, conic.apoapsis_radius_m)
        ),
    )


def propellant(request: PropellantRequest) -> PropellantResponse:
    """Propellant for a sequence of burns, by the rocket equation."""
    b = budget(request.delta_vs_ms, request.mass_kg, request.isp_s, request.mass_is)
    notices: list[Notice] = []
    if b.propellant_fraction > STAGE_FRACTION_LIMIT:
        notices.append(
            Notice(
                code="beyond_one_stage",
                severity="warning",
                message=f"Propellant would be {b.propellant_fraction:.0%} of the starting mass: "
                "more than a single stage carries.",
            )
        )
    if request.isp_s > ELECTRIC_ISP_S:
        notices.append(
            Notice(
                code="low_thrust",
                severity="warning",
                message="This is electric propulsion: its thrust is far too low for impulsive "
                "burns, and a low-thrust spiral needs more Δv than these.",
            )
        )
    return PropellantResponse(
        result=PropellantResult(
            burns=[
                BurnPropellantOut(
                    delta_v_ms=burn.delta_v_m_s,
                    mass_before_kg=burn.mass_before_kg,
                    propellant_kg=burn.propellant_kg,
                    mass_after_kg=burn.mass_after_kg,
                )
                for burn in b.burns
            ],
            start_mass_kg=b.start_mass_kg,
            final_mass_kg=b.final_mass_kg,
            propellant_kg=b.propellant_kg,
            propellant_fraction=b.propellant_fraction,
            mass_ratio=b.start_mass_kg / b.final_mass_kg,
            exhaust_velocity_ms=b.exhaust_velocity_m_s,
        ),
        model=model_info(PROPELLANT_ASSUMPTIONS, notices),
    )
