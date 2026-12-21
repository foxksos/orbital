"""The rocket equation: golden values, its identities, and the endpoint."""

from __future__ import annotations

import math
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from golden_vectors import GoldenCase, load_golden

from orbital.core.errors import DomainError
from orbital.core.model_card import model_card
from orbital.core.propellant import G0_M_S2, MassIs, budget
from orbital.main import create_app


@pytest.mark.parametrize(
    "case", [c for c in load_golden().cases if c.kind == "rocket_equation"], ids=lambda c: c.id
)
def test_rocket_equation_matches_golden(case: GoldenCase) -> None:
    b = budget(
        case.inputs["delta_vs_ms"],
        case.inputs["mass_kg"],
        case.inputs["isp_s"],
        case.inputs["mass_is"],
    )
    assert b.start_mass_kg == case.approx("start_mass_kg")
    assert b.final_mass_kg == case.approx("final_mass_kg")
    assert b.propellant_kg == case.approx("propellant_kg")
    for k, burn in enumerate(b.burns, start=1):
        assert burn.propellant_kg == case.approx(f"burn{k}_propellant_kg")


def test_identities() -> None:
    # A Δv equal to the exhaust velocity leaves 1/e of the mass (Tsiolkovsky).
    one = budget([300 * G0_M_S2], 1_000.0, 300.0)
    assert one.final_mass_kg == pytest.approx(1_000.0 / math.e, rel=1e-12)
    # Splitting a burn changes nothing: only the total Δv counts.
    split = budget([1_000.0, 2_000.0], 5_000.0, 310.0)
    whole = budget([3_000.0], 5_000.0, 310.0)
    assert split.final_mass_kg == pytest.approx(whole.final_mass_kg, rel=1e-12)
    # A coast costs nothing; start and final masses are two views of one budget.
    assert budget([0.0], 100.0, 200.0).propellant_kg == 0.0
    forward = budget([500.0, 750.0], 2_000.0, 220.0, "start")
    backward = budget([500.0, 750.0], forward.final_mass_kg, 220.0, "final")
    assert backward.start_mass_kg == pytest.approx(2_000.0, rel=1e-12)
    # g0 is standard gravity, exact.
    assert G0_M_S2 == 9.80665


def test_nonsense_is_refused() -> None:
    with pytest.raises(ValueError, match="mass"):
        budget([1.0], 0.0, 300.0)
    with pytest.raises(ValueError, match="specific impulse"):
        budget([1.0], 1.0, -1.0)
    with pytest.raises(ValueError, match="Δv"):
        budget([-1.0], 1.0, 300.0)


@pytest.mark.parametrize("mass_is", ["start", "final"])
def test_a_mass_ratio_no_rocket_has_is_refused_by_name(mass_is: MassIs) -> None:
    """exp() would overflow (final) or leave no final mass to divide by (start)."""
    with pytest.raises(DomainError) as raised:
        budget([2425.73, 1466.82], 1000.0, 0.5, mass_is)
    assert raised.value.code == "mass_ratio_out_of_range"
    assert raised.value.loc == ("isp_s",)
    # At the limit itself it still answers, with finite masses.
    ve = 300 * G0_M_S2
    edge = budget([50 * ve], 1e7, 300.0, mass_is)
    assert math.isfinite(edge.start_mass_kg)
    assert edge.final_mass_kg > 0


@pytest.fixture
def api(isolated_data_dir: Path) -> TestClient:
    return TestClient(create_app(isolated_data_dir))


def test_the_propellant_endpoint(api: TestClient) -> None:
    body = api.post(
        "/v1/maneuvers/propellant",
        json={"delta_vs_ms": [2425.73, 1466.82], "mass_kg": 1000, "mass_is": "final", "isp_s": 320},
    ).json()
    result = body["result"]
    assert result["final_mass_kg"] == pytest.approx(1000)
    assert result["start_mass_kg"] == pytest.approx(3457.0, abs=0.5)
    assert result["propellant_kg"] == pytest.approx(
        sum(b["propellant_kg"] for b in result["burns"])
    )
    assert result["mass_ratio"] == pytest.approx(result["start_mass_kg"] / 1000)
    assert result["exhaust_velocity_ms"] == pytest.approx(320 * 9.80665)
    assert body["model"]["dynamics"] == "two-body, impulsive burns"
    assert body["model"]["notices"] == []


def test_propellant_notices(api: TestClient) -> None:
    heavy = api.post(
        "/v1/maneuvers/propellant", json={"delta_vs_ms": [9000], "mass_kg": 1000, "isp_s": 300}
    ).json()
    assert [n["code"] for n in heavy["model"]["notices"]] == ["beyond_one_stage"]
    ion = api.post(
        "/v1/maneuvers/propellant", json={"delta_vs_ms": [500], "mass_kg": 1000, "isp_s": 3000}
    ).json()
    assert [n["code"] for n in ion["model"]["notices"]] == ["low_thrust"]


@pytest.mark.parametrize(
    "body",
    [
        {"delta_vs_ms": [2425.73, 1466.82], "mass_kg": 1000, "mass_is": "final", "isp_s": 0.5},
        {"delta_vs_ms": [2425.73, 1466.82], "mass_kg": 1000, "mass_is": "start", "isp_s": 0.5},
        {"delta_vs_ms": [1e9], "mass_kg": 1000, "isp_s": 320},
    ],
)
def test_extreme_inputs_get_an_explanation_not_a_crash(
    api: TestClient, body: dict[str, object]
) -> None:
    answer = api.post("/v1/maneuvers/propellant", json=body)
    assert answer.status_code == 422
    detail = answer.json()["detail"][0]
    assert detail["type"] == "mass_ratio_out_of_range"
    assert detail["loc"] == ["body", "isp_s"]
    assert "specific impulse" in detail["msg"]


@pytest.mark.parametrize(
    "body",
    [
        {"delta_vs_ms": [5], "mass_kg": 1e-6, "isp_s": 300},
        {"delta_vs_ms": [], "mass_kg": 1, "isp_s": 300},
        {"delta_vs_ms": [-5], "mass_kg": 1, "isp_s": 300},
        {"delta_vs_ms": [5], "mass_kg": 0, "isp_s": 300},
        {"delta_vs_ms": [5], "mass_kg": 1, "isp_s": 0},
        {"delta_vs_ms": [5], "mass_kg": 1, "isp_s": 300, "mass_is": "wet"},
    ],
)
def test_bad_requests(api: TestClient, body: dict[str, object]) -> None:
    assert api.post("/v1/maneuvers/propellant", json=body).status_code == 422


def test_the_model_card_documents_it() -> None:
    card = model_card()
    assert any(c.symbol == "g0" and c.value == G0_M_S2 for c in card.constants)
    assert any(f.feature == "propellant" for f in card.features)
