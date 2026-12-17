"""Conic geometry: cross-checked against aerospace-mcp and conservation laws."""

from __future__ import annotations

import math
from itertools import pairwise

import pytest
from aerospace_mcp.integrations import orbits as aerospace
from hypothesis import given
from hypothesis import strategies as st
from strategies import angles, eccentricities, inclinations, radii

from orbital.core.constants import MU_EARTH_M3S2
from orbital.core.kepler import (
    Conic,
    eccentric_from_true,
    mean_from_eccentric,
    sample_arc,
    true_from_eccentric,
)


def norm(v: tuple[float, float, float]) -> float:
    return math.sqrt(sum(c * c for c in v))


def cross(a: tuple[float, ...], b: tuple[float, ...]) -> tuple[float, float, float]:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


conics = st.builds(
    lambda rp, e, i, raan, w: Conic(rp / (1 - e), e, i, raan, w),
    radii(),
    eccentricities(),
    inclinations(),
    angles(),
    angles(),
).filter(lambda c: c.apoapsis_radius_m < 1e9)


@given(conics, angles())
def test_state_matches_aerospace_mcp(conic: Conic, nu: float) -> None:
    """Independent implementations of elements -> state vector agree."""
    reference = aerospace.elements_to_state_vector(
        aerospace.OrbitElements(
            semi_major_axis_m=conic.semi_major_axis_m,
            eccentricity=conic.eccentricity,
            inclination_deg=math.degrees(conic.inclination_rad),
            raan_deg=math.degrees(conic.raan_rad),
            arg_periapsis_deg=math.degrees(conic.arg_periapsis_rad),
            true_anomaly_deg=math.degrees(nu),
            epoch_utc="2026-01-01T00:00:00Z",
        )
    )
    position, velocity = conic.state_at(nu)
    r, v = norm(position), norm(velocity)
    assert all(
        math.isclose(a, b, abs_tol=1e-7 * r)
        for a, b in zip(position, reference.position_m, strict=True)
    )
    assert all(
        math.isclose(a, b, abs_tol=1e-7 * v)
        for a, b in zip(velocity, reference.velocity_ms, strict=True)
    )


@given(conics, angles())
def test_energy_and_angular_momentum_are_those_of_the_conic(conic: Conic, nu: float) -> None:
    position, velocity = conic.state_at(nu)
    r, v = norm(position), norm(velocity)
    assert v * v / 2 - MU_EARTH_M3S2 / r == pytest.approx(conic.specific_energy_j_kg, rel=1e-9)
    assert norm(cross(position, velocity)) == pytest.approx(
        conic.specific_angular_momentum_m2_s, rel=1e-9
    )
    assert r == pytest.approx(conic.radius_at(nu), rel=1e-12)


@given(st.floats(-4 * math.pi, 4 * math.pi), eccentricities())
def test_anomaly_conversions_round_trip_on_the_same_revolution(nu: float, e: float) -> None:
    eccentric = eccentric_from_true(nu, e)
    assert abs(eccentric - nu) < math.pi
    assert true_from_eccentric(eccentric, e) == pytest.approx(nu, abs=1e-9)


def test_kepler_equation_at_the_apsides() -> None:
    assert mean_from_eccentric(0.0, 0.7) == 0.0
    assert mean_from_eccentric(math.pi, 0.7) == pytest.approx(math.pi)


def turn_angles(points: tuple[tuple[float, float, float], ...]) -> list[float]:
    chords = [tuple(b[k] - a[k] for k in range(3)) for a, b in pairwise(points)]
    out = []
    for c1, c2 in pairwise(chords):
        cosine = sum(x * y for x, y in zip(c1, c2, strict=True)) / (norm(c1) * norm(c2))  # type: ignore[arg-type]
        out.append(math.acos(max(-1.0, min(1.0, cosine))))
    return out


@given(conics, angles(), st.sampled_from([math.radians(1.0), math.radians(2.0), math.radians(5.0)]))
def test_samples_are_smooth_timed_and_end_where_they_should(
    conic: Conic, start: float, max_turn: float
) -> None:
    polyline = sample_arc(conic, start, start + math.pi, max_turn)

    assert max(turn_angles(polyline.positions_m)) <= max_turn * 1.05
    assert all(b > a for a, b in pairwise(polyline.t_s))
    first, _ = conic.state_at_latitude_arg(start)
    last, _ = conic.state_at_latitude_arg(start + math.pi)
    scale = conic.apoapsis_radius_m
    assert all(
        math.isclose(a, b, abs_tol=1e-9 * scale)
        for a, b in zip(polyline.positions_m[0], first, strict=True)
    )
    assert all(
        math.isclose(a, b, abs_tol=1e-9 * scale)
        for a, b in zip(polyline.positions_m[-1], last, strict=True)
    )


@given(conics)
def test_half_orbit_between_apsides_takes_half_a_period(conic: Conic) -> None:
    periapsis = conic.arg_periapsis_rad
    polyline = sample_arc(conic, periapsis, periapsis + math.pi, math.radians(2.0))
    assert polyline.t_s[-1] == pytest.approx(conic.period_s / 2, rel=1e-9)


def test_circle_sampling_density() -> None:
    circle = Conic.circular(7_000e3, 0.3, 1.0)
    polyline = sample_arc(circle, 0.0, 2 * math.pi, math.radians(2.0))
    assert len(polyline.positions_m) == 181  # 180 steps of 2°


def test_arcs_must_run_forward() -> None:
    with pytest.raises(ValueError, match="forward"):
        sample_arc(Conic.circular(7_000e3, 0, 0), 1.0, 0.5, 0.1)


def test_open_or_invalid_conics_are_rejected() -> None:
    with pytest.raises(ValueError, match="eccentricity"):
        Conic(7_000e3, 1.0, 0, 0, 0)
    with pytest.raises(ValueError, match="semi-major"):
        Conic(-1.0, 0.1, 0, 0, 0)
