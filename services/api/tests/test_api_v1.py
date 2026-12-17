"""The v1 endpoints: results, notices, trajectories and error reporting."""

from __future__ import annotations

import math
from typing import Any

import pytest
from fastapi.testclient import TestClient

R_E = 6_378_137.0
LEO = R_E + 300e3
GEO = 42_164e3
LUNAR = 384_400e3


def post(client: TestClient, path: str, body: dict[str, Any]) -> Any:
    response = client.post(f"/v1{path}", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def error_of(
    client: TestClient, path: str, body: Any, *, raw: bytes | None = None
) -> dict[str, Any]:
    response = (
        client.post(f"/v1{path}", content=raw, headers={"content-type": "application/json"})
        if raw is not None
        else client.post(f"/v1{path}", json=body)
    )
    assert response.status_code == 422, response.text
    detail = response.json()["detail"]
    assert detail
    assert {"type", "loc", "msg"} <= set(detail[0])
    first: dict[str, Any] = detail[0]
    return first


def codes(model: dict[str, Any]) -> set[str]:
    return {n["code"] for n in model["notices"]}


def transfer(
    r1: float = LEO, r2: float = GEO, i1: float = 0.0, i2: float = 0.0, **extra: Any
) -> dict[str, Any]:
    return {
        "initial": {"radius_m": r1, "inclination_deg": i1},
        "target": {"radius_m": r2, "inclination_deg": i2},
        **extra,
    }


# ------------------------------------------------------------------ results


def test_hohmann_result_model_and_trajectory(client: TestClient) -> None:
    body = post(client, "/maneuvers/hohmann", transfer())

    result = body["result"]
    assert result["strategy"] == "hohmann"
    assert result["delta_v_total_ms"] == pytest.approx(3892.554, abs=1e-3)
    assert [b["role"] for b in result["burns"]] == ["departure", "arrival"]
    assert [b["argument_of_latitude_deg"] for b in result["burns"]] == pytest.approx([0, 180])
    model = body["model"]
    assert model["dynamics"] == "two-body, impulsive burns"
    assert model["central_body"] == {"name": "Earth", "mu_m3s2": 3.986004418e14, "radius_m": R_E}
    assert any("Impulsive" in a for a in model["assumptions"])
    assert codes(model) == set()  # LEO 300 km -> GEO strains nothing

    arc = body["trajectory"]["transfer_arcs"][0]
    assert arc["t_s"][0] == 0
    assert arc["t_s"][-1] == pytest.approx(result["time_of_flight_s"], abs=1e-3)
    for end, burn in (
        (arc["positions_m"][0], result["burns"][0]),
        (arc["positions_m"][-1], result["burns"][1]),
    ):
        assert end == pytest.approx(burn["position_m"], abs=2e-3)
    assert len(body["trajectory"]["initial_orbit"]["positions_m"]) == 181


def test_trajectory_can_be_left_out(client: TestClient) -> None:
    body = post(client, "/maneuvers/hohmann", transfer(include_trajectory=False))
    assert body["trajectory"] is None


def test_plane_change_combined_and_separate(client: TestClient) -> None:
    combined = post(client, "/maneuvers/plane-change", transfer(i1=28.5))["result"]
    separate_body = post(client, "/maneuvers/plane-change", transfer(i1=28.5, strategy="separate"))
    separate = separate_body["result"]

    assert combined["delta_v_total_ms"] == pytest.approx(4255.956, abs=1e-3)
    assert separate["delta_v_total_ms"] == pytest.approx(5406.233, abs=1e-3)
    assert combined["burns"][1]["plane_change_deg"] == pytest.approx(28.5)
    assert [b["role"] for b in separate["burns"]] == ["departure", "arrival", "plane_change"]
    assert "combined_plane_change_cheaper" in codes(separate_body["model"])


def test_equal_radii_make_a_pure_plane_change(client: TestClient) -> None:
    result = post(client, "/maneuvers/plane-change", transfer(r2=LEO, i1=28.5))["result"]
    assert result["strategy"] == "pure_plane_change"
    assert len(result["burns"]) == 1
    assert result["time_of_flight_s"] == 0


def test_bi_elliptic_reports_its_trade_off(client: TestClient) -> None:
    body = post(
        client, "/maneuvers/bi-elliptic", transfer(r2=LUNAR, intermediate_radius_m=2 * LUNAR)
    )

    assert body["result"]["delta_v_total_ms"] == pytest.approx(3803.920, abs=1e-3)
    assert body["result"]["intermediate_radius_m"] == 2 * LUNAR
    assert len(body["trajectory"]["transfer_arcs"]) == 2
    assert {"bi_elliptic_comparison", "moon_ignored", "third_body_perturbations"} <= codes(
        body["model"]
    )
    comparison = next(n for n in body["model"]["notices"] if n["code"] == "bi_elliptic_comparison")
    assert "saves 133 m/s" in comparison["message"]


def test_hohmann_to_lunar_distance_warns_and_hints(client: TestClient) -> None:
    model = post(client, "/maneuvers/hohmann", transfer(r2=LUNAR))["model"]
    assert {"moon_ignored", "third_body_perturbations", "bi_elliptic_cheaper_available"} == codes(
        model
    )


def test_low_orbits_warn_about_drag(client: TestClient) -> None:
    model = post(client, "/maneuvers/hohmann", transfer(r1=R_E + 200e3))["model"]
    assert "atmospheric_drag" in codes(model)


def test_compare_ranks_strategies_and_isolates_failures(client: TestClient) -> None:
    body = post(
        client,
        "/maneuvers/compare",
        transfer(
            i1=28.5,
            strategies=[
                {"kind": "hohmann", "key": "plain"},
                {"kind": "plane_change", "strategy": "separate", "key": "separate"},
                {"kind": "plane_change", "key": "combined"},
                {"kind": "bi_elliptic", "intermediate_radius_m": 100_000e3, "key": "bi"},
                {"kind": "bi_elliptic", "intermediate_radius_m": 2e9},
            ],
        ),
    )
    outcomes = {o["key"]: o for o in body["outcomes"]}
    assert outcomes["plain"]["error"]["code"] == "orbits_not_coplanar"
    assert outcomes["strategy-5"]["error"] == {
        "code": "outside_earth_soi",
        "message": outcomes["strategy-5"]["error"]["message"],
        "loc": ["strategies", 4, "intermediate_radius_m"],
    }
    assert outcomes["bi"]["result"]["delta_v_total_ms"] == pytest.approx(4401.622, abs=1e-3)
    assert body["lowest_delta_v_key"] == "combined"
    assert body["shortest_time_key"] in {"separate", "combined"}
    assert len(body["reference_orbits"]["initial_orbit"]["positions_m"]) == 181


def test_bi_elliptic_sweep_starts_at_the_hohmann_baseline(client: TestClient) -> None:
    body = post(
        client,
        "/maneuvers/bi-elliptic/sweep",
        {"initial": {"radius_m": LEO}, "target": {"radius_m": LUNAR}, "points": 16},
    )

    points = body["points"]
    assert len(points) == 16
    assert points[0]["intermediate_radius_m"] == LUNAR
    assert points[0]["delta_v_total_ms"] == pytest.approx(
        body["baseline"]["delta_v_total_ms"], rel=1e-9
    )
    assert points[-1]["intermediate_radius_m"] == 924_500e3
    assert body["lowest_delta_v"]["delta_v_total_ms"] < body["baseline"]["delta_v_total_ms"]


def test_orbit_properties_of_an_iss_like_orbit(client: TestClient) -> None:
    body = post(
        client,
        "/orbits/properties",
        {
            "elements": {
                "semi_major_axis_m": R_E + 420e3,
                "eccentricity": 0.0005,
                "inclination_deg": 51.64,
            },
            "true_anomaly_deg": 90,
        },
    )
    result = body["result"]
    assert result["period_s"] / 60 == pytest.approx(92.97, abs=5e-3)
    assert result["periapsis_altitude_m"] == pytest.approx(420e3 - 0.0005 * (R_E + 420e3))
    assert result["periapsis_speed_ms"] > result["apoapsis_speed_ms"]
    state = result["state"]
    assert math.hypot(*state["velocity_ms"]) == pytest.approx(state["speed_ms"])
    assert state["flight_path_angle_deg"] > 0  # climbing after periapsis


def test_orbit_sample_draws_one_orbit_from_periapsis(client: TestClient) -> None:
    body = post(
        client,
        "/orbits/sample",
        {
            "elements": {
                "semi_major_axis_m": 26_600e3,
                "eccentricity": 0.74,
                "inclination_deg": 63.4,
                "arg_periapsis_deg": 270,
            }
        },
    )
    polyline = body["polyline"]
    assert polyline["t_s"][-1] == pytest.approx(body["period_s"], abs=1e-3)
    assert polyline["positions_m"][0] == pytest.approx(polyline["positions_m"][-1], abs=1e-2)
    periapsis = 26_600e3 * (1 - 0.74)
    assert math.hypot(*polyline["positions_m"][0]) == pytest.approx(periapsis, abs=1e-2)


def test_model_card(client: TestClient) -> None:
    response = client.get("/v1/model-card")
    assert response.status_code == 200
    card = response.json()
    assert {c["symbol"]: c["value"] for c in card["constants"]}["μ⊕"] == 3.986004418e14
    assert "Educational use only" in card["disclaimer"]


# ------------------------------------------------------------------ errors


@pytest.mark.parametrize(
    ("path", "body", "code", "loc"),
    [
        (
            "/maneuvers/hohmann",
            transfer(r1=R_E + 90e3),
            "below_minimum_altitude",
            ["body", "initial", "radius_m"],
        ),
        (
            "/maneuvers/hohmann",
            transfer(r2=1e9),
            "outside_earth_soi",
            ["body", "target", "radius_m"],
        ),
        (
            "/maneuvers/hohmann",
            transfer(i2=10),
            "orbits_not_coplanar",
            ["body", "target", "inclination_deg"],
        ),
        (
            "/maneuvers/hohmann",
            transfer(r2=LEO),
            "no_transfer_needed",
            ["body", "target", "radius_m"],
        ),
        (
            "/maneuvers/plane-change",
            transfer(),
            "no_plane_change",
            ["body", "target", "inclination_deg"],
        ),
        (
            "/maneuvers/bi-elliptic",
            transfer(intermediate_radius_m=30_000e3),
            "intermediate_radius_too_small",
            ["body", "intermediate_radius_m"],
        ),
        (
            "/maneuvers/bi-elliptic",
            transfer(intermediate_radius_m=5 * LUNAR),
            "outside_earth_soi",
            ["body", "intermediate_radius_m"],
        ),
        (
            "/maneuvers/bi-elliptic/sweep",
            {"initial": {"radius_m": LEO}, "target": {"radius_m": LEO}},
            "no_transfer_needed",
            ["body", "target", "radius_m"],
        ),
        (
            "/orbits/properties",
            {"elements": {"semi_major_axis_m": 7e6, "eccentricity": 0.1}},
            "below_minimum_altitude",
            ["body", "elements", "semi_major_axis_m"],
        ),
        (
            "/orbits/sample",
            {"elements": {"semi_major_axis_m": 6e8, "eccentricity": 0.6}},
            "outside_earth_soi",
            ["body", "elements", "semi_major_axis_m"],
        ),
    ],
)
def test_physical_limits_are_clear_422s(
    client: TestClient, path: str, body: Any, code: str, loc: list[Any]
) -> None:
    error = error_of(client, path, body)
    assert error["type"] == code
    assert error["loc"] == loc
    assert len(error["msg"]) > 40  # an explanation, not just a code


@pytest.mark.parametrize(
    ("path", "body", "code"),
    [
        ("/maneuvers/hohmann", transfer(r1=-5), "greater_than"),
        ("/maneuvers/hohmann", transfer(i1=181), "less_than_equal"),
        ("/maneuvers/hohmann", {**transfer(), "units": "km"}, "extra_forbidden"),
        ("/maneuvers/hohmann", {"initial": {"radius_m": LEO}}, "missing"),
        (
            "/orbits/properties",
            {"elements": {"semi_major_axis_m": 7e7, "eccentricity": 1.0}},
            "less_than",
        ),
        ("/maneuvers/compare", transfer(strategies=[]), "too_short"),
        ("/maneuvers/compare", transfer(strategies=[{"kind": "warp"}]), "union_tag_invalid"),
        (
            "/maneuvers/compare",
            transfer(strategies=[{"kind": "hohmann", "key": "a"}, {"kind": "hohmann", "key": "a"}]),
            "value_error",
        ),
        (
            "/maneuvers/bi-elliptic/sweep",
            {"initial": {"radius_m": LEO}, "target": {"radius_m": GEO}, "points": 500},
            "less_than_equal",
        ),
    ],
)
def test_malformed_requests_are_422s(client: TestClient, path: str, body: Any, code: str) -> None:
    assert error_of(client, path, body)["type"] == code


def test_non_finite_numbers_are_rejected(client: TestClient) -> None:
    raw = b'{"initial": {"radius_m": NaN}, "target": {"radius_m": 42164000}}'
    assert error_of(client, "/maneuvers/hohmann", None, raw=raw)["type"] == "finite_number"
