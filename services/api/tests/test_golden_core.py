"""ORBITAL's service layer against the independently derived golden vectors."""

from __future__ import annotations

import pytest
from golden_vectors import GoldenCase, load_golden

from orbital.core import service
from orbital.core.errors import DomainError
from orbital.core.models import (
    BiEllipticRequest,
    CircularOrbit,
    HohmannRequest,
    OrbitElements,
    OrbitPropertiesRequest,
    PlaneChangeRequest,
    TransferResponse,
)

SERVICE_KINDS = {"hohmann", "bi_elliptic", "plane_change", "orbit_period"}
CASES = [c for c in load_golden().cases if c.kind in SERVICE_KINDS]


def orbits(case: GoldenCase) -> dict[str, CircularOrbit]:
    """Only |Δi| matters, so the inclination change sits on the initial orbit."""
    di = float(case.inputs.get("inclination_change_deg", 0.0))
    return {
        "initial": CircularOrbit(radius_m=case.inputs["r1_m"], inclination_deg=di),
        "target": CircularOrbit(radius_m=case.inputs["r2_m"], inclination_deg=0.0),
    }


def run(case: GoldenCase) -> TransferResponse | float:
    if case.kind == "hohmann":
        return service.hohmann(HohmannRequest(**orbits(case), include_trajectory=False))
    if case.kind == "bi_elliptic":
        return service.bi_elliptic(
            BiEllipticRequest(
                **orbits(case), intermediate_radius_m=case.inputs["rb_m"], include_trajectory=False
            )
        )
    if case.kind == "plane_change":
        return service.plane_change(
            PlaneChangeRequest(
                **orbits(case), strategy=case.inputs["strategy"], include_trajectory=False
            )
        )
    elements = OrbitElements(
        semi_major_axis_m=case.inputs["semi_major_axis_m"],
        eccentricity=case.inputs["eccentricity"],
    )
    return service.orbit_properties(OrbitPropertiesRequest(elements=elements)).result.period_s


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.id)
def test_service_matches_golden(case: GoldenCase) -> None:
    if case.expected_error is not None:
        with pytest.raises(DomainError) as raised:
            run(case)
        assert raised.value.code == case.expected_error
        return

    outcome = run(case)
    assert case.expected is not None
    if isinstance(outcome, float):
        assert outcome == case.approx("period_s")
        return
    result = outcome.result
    assert result.delta_v_total_ms == case.approx("delta_v_total_ms")
    assert result.time_of_flight_s == case.approx("tof_s")
    burn_fields = sorted(f for f in case.expected if f.startswith("delta_v") and f[7:-3].isdigit())
    assert len(result.burns) == len(burn_fields), "burn count differs from the derivation"
    for burn, field in zip(result.burns, burn_fields, strict=True):
        assert burn.delta_v_ms == case.approx(field), field


def test_every_golden_case_is_exercised() -> None:
    kinds = {c.kind for c in load_golden().cases}
    # j2_raan_drift is checked against aerospace-mcp in the dependency gate; j2_secular
    # against orbital.core.j2 in test_j2.py; rocket_equation in test_propellant.py.
    assert kinds - SERVICE_KINDS == {"j2_raan_drift", "j2_secular", "rocket_equation"}
