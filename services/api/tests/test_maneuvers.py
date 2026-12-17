"""Properties every transfer plan must satisfy, for arbitrary valid inputs."""

from __future__ import annotations

import math

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st
from strategies import inclinations, radii

from orbital.core import maneuvers
from orbital.core.maneuvers import TransferPlan


def norm(v: tuple[float, float, float]) -> float:
    return math.sqrt(sum(c * c for c in v))


def dot(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def check_plan_consistency(plan: TransferPlan) -> None:
    """Geometry and bookkeeping agree with the closed-form Δv values."""
    for burn in plan.burns:
        # The closed-form magnitude equals |v_after - v_before| from the conics.
        assert norm(burn.delta_v_vector_ms()) == pytest.approx(burn.delta_v_ms, rel=1e-7, abs=1e-6)
        # The burn happens at the stated radius, on both orbits (position continuity).
        before, _ = burn.before.state_at_latitude_arg(burn.latitude_arg_rad)
        after, _ = burn.after.state_at_latitude_arg(burn.latitude_arg_rad)
        assert norm(before) == pytest.approx(burn.radius_m, rel=1e-9)
        assert norm([a - b for a, b in zip(before, after, strict=True)]) <= 1e-6 * burn.radius_m  # type: ignore[arg-type]
    assert [b.time_s for b in plan.burns] == sorted(b.time_s for b in plan.burns)
    assert plan.time_of_flight_s == pytest.approx(
        math.fsum(c.duration_s for c in plan.coasts), rel=1e-12
    )
    assert plan.burns[0].before == plan.initial
    assert plan.burns[-1].after == plan.target


distinct_radii = st.tuples(radii(), radii()).filter(lambda r: abs(r[0] - r[1]) > 1.0)


@given(distinct_radii, inclinations(), st.floats(0.0, 6.0))
def test_hohmann_plans_are_consistent_and_symmetric(radii_pair, inclination, raan) -> None:
    r1, r2 = radii_pair
    plan = maneuvers.hohmann(r1, r2, inclination, raan)
    check_plan_consistency(plan)
    reverse = maneuvers.hohmann(r2, r1, inclination, raan)
    assert plan.delta_v_total_ms == pytest.approx(reverse.delta_v_total_ms, rel=1e-12)
    assert plan.time_of_flight_s == pytest.approx(reverse.time_of_flight_s, rel=1e-12)
    # Climbing burns are prograde, descending burns retrograde.
    departure = plan.burns[0]
    _, v_before = departure.before.state_at_latitude_arg(0.0)
    assert (dot(departure.delta_v_vector_ms(), v_before) > 0) == (r2 > r1)


@given(
    distinct_radii,
    inclinations(),
    inclinations(),
    st.sampled_from(["separate", "combined_at_apoapsis"]),
)
def test_plane_change_plans_are_consistent(radii_pair, i1, i2, strategy) -> None:
    assume(abs(i1 - i2) > 1e-6)
    plan = maneuvers.hohmann_with_plane_change(*radii_pair, i1, i2, 0.7, strategy)
    check_plan_consistency(plan)
    assert math.fsum(b.plane_change_rad for b in plan.burns) == pytest.approx(abs(i2 - i1))


@given(distinct_radii, inclinations(), inclinations())
def test_combining_the_plane_change_never_costs_more(radii_pair, i1, i2) -> None:
    combined = maneuvers.hohmann_with_plane_change(*radii_pair, i1, i2, 0.0, "combined_at_apoapsis")
    separate = maneuvers.hohmann_with_plane_change(*radii_pair, i1, i2, 0.0, "separate")
    assert combined.delta_v_total_ms <= separate.delta_v_total_ms * (1 + 1e-12)


@given(distinct_radii, inclinations())
def test_a_tiny_plane_change_costs_almost_nothing_extra(radii_pair, inclination) -> None:
    hohmann = maneuvers.hohmann(*radii_pair, inclination, 0.0)
    nearly = maneuvers.hohmann_with_plane_change(
        *radii_pair, inclination, inclination + 1e-9, 0.0, "combined_at_apoapsis"
    )
    assert nearly.delta_v_total_ms == pytest.approx(hohmann.delta_v_total_ms, rel=1e-6)


@given(radii(), radii(), st.floats(1.0, 50.0), inclinations(), inclinations())
def test_bi_elliptic_plans_are_consistent(r1, r2, rb_factor, i1, i2) -> None:
    rb = min(max(r1, r2) * rb_factor, 2e9)
    plan = maneuvers.bi_elliptic(r1, r2, rb, i1, i2, 0.3)
    check_plan_consistency(plan)
    assert plan.burns[1].radius_m == rb


@given(distinct_radii, inclinations(), inclinations())
def test_bi_elliptic_with_rb_at_the_larger_radius_is_the_best_hohmann(radii_pair, i1, i2) -> None:
    r1, r2 = radii_pair
    best = maneuvers.best_two_impulse(r1, r2, i1, i2, 0.0)
    degenerate = maneuvers.bi_elliptic(r1, r2, max(r1, r2), i1, i2, 0.0)
    assert degenerate.delta_v_total_ms == pytest.approx(best.delta_v_total_ms, rel=1e-9, abs=1e-9)
    # With r_b at the larger radius one of the two half-ellipses is that circle itself:
    # the bi-elliptic family's limit coasts half a revolution on it with zero Δv.
    idle = maneuvers.Conic.circular(max(r1, r2), 0, 0).period_s / 2
    assert degenerate.time_of_flight_s == pytest.approx(best.time_of_flight_s + idle, rel=1e-9)


@given(radii(), inclinations(), inclinations())
def test_pure_plane_change(radius, i1, i2) -> None:
    plan = maneuvers.pure_plane_change(radius, i1, i2, 1.2)
    check_plan_consistency(plan)
    assert plan.time_of_flight_s == 0.0


def test_bi_elliptic_requires_rb_at_least_the_larger_radius() -> None:
    with pytest.raises(ValueError, match="r_b"):
        maneuvers.bi_elliptic(7e6, 42e6, 30e6, 0, 0, 0)


def test_equal_radii_with_a_plane_change_use_the_pure_maneuver() -> None:
    with pytest.raises(ValueError, match="pure_plane_change"):
        maneuvers.hohmann_with_plane_change(7e6, 7e6, 0.1, 0.2, 0, "separate")
    assert maneuvers.best_two_impulse(7e6, 7e6, 0.1, 0.2, 0).strategy == "pure_plane_change"


def test_bi_elliptic_crossover_ratios() -> None:
    """Classical results: bi-elliptic beats Hohmann above r2/r1 = 11.94 (r_b -> inf) and
    for every r_b > r2 above 15.58."""
    r1 = 7e6

    def saving(ratio: float, rb_factor: float) -> float:
        hohmann = maneuvers.hohmann(r1, ratio * r1, 0, 0)
        bi = maneuvers.bi_elliptic(r1, ratio * r1, rb_factor * ratio * r1, 0, 0, 0)
        return hohmann.delta_v_total_ms - bi.delta_v_total_ms

    assert saving(11.9, 1e6) < 0 < saving(12.0, 1e6)
    assert saving(15.5, 1.001) < 0 < saving(15.7, 1.001)
