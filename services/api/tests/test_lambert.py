"""Lambert transfers: textbook examples, Kepler propagation of each arc, and the endpoint."""

from __future__ import annotations

import math
from collections.abc import Iterator
from pathlib import Path

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from numpy.typing import NDArray
from test_catalog import CelesTrak

from orbital.analysis.lambert import (
    LambertError,
    cheapest,
    min_radius_m,
    solve,
)
from orbital.core.constants import MU_EARTH_M3S2, R_EARTH_M
from orbital.core.kepler import Conic, eccentric_from_mean
from orbital.main import create_app

STATIONS = (Path(__file__).parent / "fixtures" / "celestrak_stations.csv").read_bytes()
RESOURCE = (Path(__file__).parent / "fixtures" / "celestrak_resource.csv").read_bytes()
KM = 1e3


def fg_propagate(r: NDArray[np.float64], v: NDArray[np.float64], t: float) -> NDArray[np.float64]:
    """Two-body position after t seconds, by Lagrange's f and g in the eccentric anomaly
    (elliptic orbits): frame-free, and independent of any Lambert solver."""
    mu = MU_EARTH_M3S2
    r0 = float(np.linalg.norm(r))
    a = 1.0 / (2.0 / r0 - float(np.dot(v, v)) / mu)
    e = float(np.linalg.norm(np.cross(v, np.cross(r, v)) / mu - r / r0))
    n = math.sqrt(mu / a**3)
    e_sin = float(np.dot(r, v)) / math.sqrt(mu * a)
    e_cos = 1.0 - r0 / a
    big_e0 = math.atan2(e_sin, e_cos)
    big_e = eccentric_from_mean(big_e0 - e_sin + n * t, e)
    d = big_e - big_e0
    f = 1.0 - a / r0 * (1.0 - math.cos(d))
    g = t - (d - math.sin(d)) / n
    return f * r + g * v


def test_vallados_example_7_5() -> None:
    """Vallado, Fundamentals of Astrodynamics and Applications, 4th ed., Example 7-5."""
    r1 = np.array([15945.34, 0.0, 0.0]) * KM
    r2 = np.array([12214.83899, 10249.46731, 0.0]) * KM
    arc = solve(r1, r2, 76 * 60, prograde=True)
    assert arc.v1_m_s / KM == pytest.approx([2.058913, 2.915965, 0.0], abs=5e-5)
    assert arc.v2_m_s / KM == pytest.approx([-3.451565, 0.910315, 0.0], abs=5e-5)
    assert arc.revolutions == 0
    assert arc.branch == "direct"
    assert np.linalg.norm(fg_propagate(r1, arc.v1_m_s, 76 * 60) - r2) < 1.0  # metres


def test_curtis_example_5_2() -> None:
    """Curtis, Orbital Mechanics for Engineering Students, Example 5.2 (mu = 398,600 km^3/s^2,
    so the printed four figures, not more)."""
    r1 = np.array([5000.0, 10000.0, 2100.0]) * KM
    r2 = np.array([-14600.0, 2500.0, 7000.0]) * KM
    arc = solve(r1, r2, 3600.0, prograde=True)
    assert arc.v1_m_s / KM == pytest.approx([-5.9925, 1.9254, 3.2456], abs=2e-3)
    assert arc.v2_m_s / KM == pytest.approx([-3.3125, -4.1966, -0.38529], abs=2e-3)
    assert np.linalg.norm(fg_propagate(r1, arc.v1_m_s, 3600.0) - r2) < 1.0


@pytest.mark.parametrize(("revolutions", "low_path"), [(0, True), (1, True), (1, False), (2, True)])
def test_every_arc_reaches_the_target_in_time(revolutions: int, low_path: bool) -> None:
    r1 = np.array([7000.0, 0.0, 500.0]) * KM
    r2 = np.array([-3000.0, 6800.0, 1500.0]) * KM
    tof = 4 * 3600.0 + revolutions * 6000.0
    arc = solve(r1, r2, tof, prograde=True, revolutions=revolutions, low_path=low_path)
    assert np.linalg.norm(fg_propagate(r1, arc.v1_m_s, tof) - r2) < 1.0


def test_impossible_arcs_are_refused() -> None:
    r = np.array([7000.0, 0.0, 0.0]) * KM
    with pytest.raises(LambertError):
        solve(r, -r, 3000.0, prograde=True)  # 180 degrees: no unique plane
    with pytest.raises(LambertError):
        solve(r, np.array([0.0, 7000.0, 0.0]) * KM, 600.0, prograde=True, revolutions=3)


def test_the_lowest_point_of_an_arc() -> None:
    ellipse = Conic(10_000 * KM, 0.3, 0.4, 0.2, 1.0)
    rp = ellipse.periapsis_radius_m
    states = {nu: ellipse.state_at(math.radians(nu)) for nu in (-60, 60, 120)}
    r_a, v_a = (np.array(x) for x in states[-60])
    r_b = np.array(states[60][0])
    r_c = np.array(states[120][0])
    # Through the periapsis, from -60 to +60 degrees.
    assert min_radius_m(r_a, v_a, r_b, 0) == pytest.approx(rp, rel=1e-12)
    # Not through it, from +60 to +120: the lower end.
    r_b_vec, v_b = (np.array(x) for x in states[60])
    assert min_radius_m(r_b_vec, v_b, r_c, 0) == pytest.approx(np.linalg.norm(r_b), rel=1e-12)
    # A whole revolution passes it whatever the ends.
    assert min_radius_m(r_b_vec, v_b, r_c, 1) == pytest.approx(rp, rel=1e-12)


def test_the_cheapest_arc_goes_the_chasers_way() -> None:
    """A retrograde chaser (sun-synchronous) gets a retrograde arc, not one that turns it
    round at kilometres a second; and a coplanar Hohmann-like transfer costs what Hohmann's
    two tangent burns do."""
    r1 = R_EARTH_M + 700e3
    r2 = R_EARTH_M + 1_200e3
    v1c, v2c = math.sqrt(MU_EARTH_M3S2 / r1), math.sqrt(MU_EARTH_M3S2 / r2)
    a = (r1 + r2) / 2
    hohmann = (math.sqrt(MU_EARTH_M3S2 * (2 / r1 - 1 / a)) - v1c) + (
        v2c - math.sqrt(MU_EARTH_M3S2 * (2 / r2 - 1 / a))
    )
    tof = math.pi * math.sqrt(a**3 / MU_EARTH_M3S2)
    for sign in (1.0, -1.0):  # prograde, then retrograde (the same orbit flown backwards)
        chaser_r, chaser_v = np.array([r1, 0.0, 0.0]), np.array([0.0, sign * v1c, 0.0])
        # Almost opposite (179 degrees): exactly 180 has no unique plane.
        angle = sign * math.radians(179.0)
        target_r = r2 * np.array([math.cos(angle), math.sin(angle), 0.0])
        target_v = sign * v2c * np.array([-math.sin(angle), math.cos(angle), 0.0])
        best = cheapest(chaser_r, chaser_v, target_r, target_v, tof * 179 / 180)
        assert best is not None
        assert best.arc.revolutions == 0
        assert best.delta_v_m_s == pytest.approx(hohmann, rel=0.02)
        assert best.safe


def _circular(i_deg: float, raan_deg: float, u_deg: float) -> tuple[NDArray[np.float64], ...]:
    """A circular 700-km orbit's state at argument of latitude u."""
    r = R_EARTH_M + 700e3
    v = math.sqrt(MU_EARTH_M3S2 / r)
    i, o, u = (math.radians(x) for x in (i_deg, raan_deg, u_deg))
    p = np.array(
        [
            math.cos(o) * math.cos(u) - math.sin(o) * math.sin(u) * math.cos(i),
            math.sin(o) * math.cos(u) + math.cos(o) * math.sin(u) * math.cos(i),
            math.sin(u) * math.sin(i),
        ]
    )
    q = np.array(
        [
            -math.cos(o) * math.sin(u) - math.sin(o) * math.cos(u) * math.cos(i),
            -math.sin(o) * math.sin(u) + math.cos(o) * math.cos(u) * math.cos(i),
            math.cos(u) * math.sin(i),
        ]
    )
    return r * p, v * q


@pytest.mark.parametrize("inclination", [85.0, 89.0, 89.8, 90.0, 90.2, 91.0, 95.0])
def test_a_near_polar_chaser_keeps_its_direction(inclination: float) -> None:
    """Near a polar orbit the chaser's angular momentum barely points up or down; a target in
    a plane 5 degrees of RAAN away must still be reached turning the chaser's way."""
    r1, v1 = _circular(inclination, 0.0, 30.0)
    r2, v2 = _circular(inclination, 5.0, 110.0)  # 80 degrees ahead
    tof = 80 / 360 * 2 * math.pi * math.sqrt((R_EARTH_M + 700e3) ** 3 / MU_EARTH_M3S2)
    best = cheapest(r1, v1, r2, v2, tof)
    assert best is not None
    assert float(np.dot(np.cross(r1, best.arc.v1_m_s), np.cross(r1, v1))) > 0
    # A 5-degree plane change at 7.5 km/s, roughly, not a reversal at 15 km/s and more.
    assert best.delta_v_m_s < 1_000


# ---------------------------------------------------------------- the endpoint

EPOCH = "2026-12-19T09:12:58Z"


@pytest.fixture
def api(isolated_data_dir: Path) -> Iterator[TestClient]:
    celestrak = CelesTrak()
    celestrak.queue(STATIONS)
    celestrak.queue(RESOURCE)
    app = create_app(isolated_data_dir, transport=httpx.MockTransport(celestrak.handle))
    app.state.sleep = lambda _seconds: None
    with TestClient(app) as client:
        for group in ("stations", "resource"):
            assert client.post(f"/v1/data/groups/{group}/refresh").status_code == 200
        yield client


def test_a_transfer_sweep_between_catalog_satellites(api: TestClient) -> None:
    body = api.get(
        "/v1/analysis/satellites/25544/transfer",
        params={
            "to": 48274,
            "depart": EPOCH,
            "tof_min_s": 1800,
            "tof_max_s": 3 * 3600,
            "steps": 40,
        },
    ).json()
    assert body["from_element_set"]["object_name"] == "ISS (ZARYA)"
    assert body["to_element_set"]["object_name"] == "CSS (TIANHE)"
    assert body["prograde"] is True
    points = body["points"]
    assert len(points) + body["failed"] == 40
    assert points[0]["tof_s"] == pytest.approx(1800)
    assert points[-1]["tof_s"] == pytest.approx(3 * 3600)
    for p in points:
        assert p["delta_v_ms"] == pytest.approx(p["delta_v1_ms"] + p["delta_v2_ms"])
        assert p["safe"] == (p["min_altitude_km"] >= 100)
    best = body["best"]
    assert best is not None
    assert best["safe"]
    assert best["delta_v_ms"] == min(p["delta_v_ms"] for p in points if p["safe"])
    # A 10-degree plane change at 7.7 km/s costs at least a kilometre a second.
    assert best["delta_v_ms"] > 1_000
    assert any("Two-body arcs" in note for note in body["notes"])


def test_a_sun_synchronous_chaser_transfers_retrograde(api: TestClient) -> None:
    body = api.get(
        "/v1/analysis/satellites/40697/transfer",
        params={"to": 39084, "depart": "2026-12-20T04:00:00Z", "steps": 24},
    ).json()
    assert body["prograde"] is False
    assert body["best"] is not None


def test_transfer_errors(api: TestClient) -> None:
    same = api.get("/v1/analysis/satellites/25544/transfer", params={"to": 25544})
    assert same.status_code == 422
    assert same.json()["detail"][0]["type"] == "same_satellite"
    missing = api.get("/v1/analysis/satellites/25544/transfer", params={"to": 1})
    assert missing.status_code == 404
    backwards = api.get(
        "/v1/analysis/satellites/25544/transfer",
        params={"to": 48274, "tof_min_s": 7200, "tof_max_s": 3600},
    )
    assert backwards.status_code == 422
