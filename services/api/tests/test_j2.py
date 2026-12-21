"""J2 secular drift: against the golden derivation, published values and SGP4's own rates."""

from __future__ import annotations

import math
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from golden_vectors import GoldenCase, load_golden
from test_catalog import CelesTrak
from test_ephemeris import _sat

from orbital.analysis.propagation import omm_fields, satrec
from orbital.catalog.gp import parse_omm_csv
from orbital.core.constants import R_EARTH_M
from orbital.core.j2 import (
    CRITICAL_INCLINATION_DEG,
    cycle_days,
    deg_per_day,
    secular_rates,
    sun_synchronous_inclination,
)
from orbital.main import create_app

STATIONS = (Path(__file__).parent / "fixtures" / "celestrak_stations.csv").read_bytes()
SGP4_DEG_PER_DAY = 180 / math.pi * 1440  # SGP4's rates are in radians a minute


@pytest.mark.parametrize(
    "case", [c for c in load_golden().cases if c.kind == "j2_secular"], ids=lambda c: c.id
)
def test_j2_matches_golden(case: GoldenCase) -> None:
    a, e = case.inputs["semi_major_axis_m"], case.inputs["eccentricity"]
    assert case.expected is not None
    if "sun_synchronous_inclination_deg" in case.expected:
        i = sun_synchronous_inclination(a, e)
        assert i is not None
        assert math.degrees(i) == case.approx("sun_synchronous_inclination_deg")
        return
    rates = secular_rates(a, e, math.radians(case.inputs["inclination_deg"]))
    assert deg_per_day(rates.raan) == case.approx("raan_rate_deg_per_day")
    assert deg_per_day(rates.arg_perigee) == case.approx("arg_perigee_rate_deg_per_day")


def test_published_values() -> None:
    # A sun-synchronous orbit at 800 km is inclined about 98.6° (the commonly quoted figure).
    i = sun_synchronous_inclination(R_EARTH_M + 800e3, 0.0)
    assert i is not None
    assert math.degrees(i) == pytest.approx(98.6, abs=0.05)
    # The critical inclination: arccos(1 / sqrt(5)).
    assert pytest.approx(63.4349, abs=1e-4) == CRITICAL_INCLINATION_DEG
    # A polar orbit's node stands still; the ISS's turns about 5° a day, westward.
    polar = secular_rates(R_EARTH_M + 500e3, 0.0, math.pi / 2)
    assert polar.raan == pytest.approx(0, abs=1e-20)
    assert cycle_days(polar.raan) is None  # not ~1e17 days from cos(90°) = 6e-17
    iss = secular_rates(R_EARTH_M + 420e3, 0.0005, math.radians(51.64))
    assert deg_per_day(iss.raan) == pytest.approx(-4.95, abs=0.05)
    assert cycle_days(iss.raan) == pytest.approx(72.8, abs=0.5)
    assert cycle_days(0.0) is None
    # J2 speeds up the mean motion of a low, moderately inclined orbit.
    assert iss.mean_anomaly > iss.mean_motion


def test_no_sun_synchronous_orbit_high_up() -> None:
    """J2 weakens as 1/a^3.5: beyond about 12,350 km (circular) it cannot keep up with the Sun."""
    assert sun_synchronous_inclination(12_300e3, 0.0) is not None
    assert sun_synchronous_inclination(12_400e3, 0.0) is None
    assert sun_synchronous_inclination(26_560e3, 0.0) is None
    # An eccentric orbit's smaller p strengthens J2: a sun-synchronous one reaches further.
    assert sun_synchronous_inclination(14_000e3, 0.5) is not None


def test_nonsense_is_refused() -> None:
    with pytest.raises(ValueError, match="semi-major axis"):
        secular_rates(-1.0, 0.0, 0.0)
    with pytest.raises(ValueError, match="eccentricity"):
        secular_rates(7e6, 1.0, 0.0)


SGP4_CASES = [
    *(r.object_name for r in parse_omm_csv(STATIONS)[:3]),
    "gps",
    "geo",
    "molniya",
    "mms",
]


@pytest.mark.parametrize("name", SGP4_CASES)
def test_j2_agrees_with_sgp4s_secular_rates(name: str) -> None:
    """SGP4 (Vallado's implementation, an independent code) has secular rates of its own, with
    J2 squared and J4 terms: first-order J2 is within a few tenths of a percent of them."""
    records = {r.object_name: r for r in parse_omm_csv(STATIONS)}
    sat = satrec(omm_fields(records[name])) if name in records else _sat(name)[0]
    a = sat.a * sat.radiusearthkm * 1000  # Brouwer mean semi-major axis
    rates = secular_rates(a, sat.ecco, sat.inclo)
    node, sgp4_node = deg_per_day(rates.raan), sat.nodedot * SGP4_DEG_PER_DAY
    assert node == pytest.approx(sgp4_node, rel=5e-3)
    assert deg_per_day(rates.arg_perigee) == pytest.approx(sat.argpdot * SGP4_DEG_PER_DAY, abs=0.02)


# ---------------------------------------------------------------- the endpoint

RESOURCE = (Path(__file__).parent / "fixtures" / "celestrak_resource.csv").read_bytes()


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


def _mltan_by_hand(epoch_iso: str, raan_deg: float) -> float:
    """UT + (node - GMST) / 15, GMST by Vallado eq. 3-47 with UT1 taken as UTC."""
    moment = datetime.fromisoformat(epoch_iso)
    centuries = (moment - datetime(2000, 1, 1, 12, tzinfo=UTC)).total_seconds() / 86_400 / 36_525
    seconds = 67_310.54841 + (876_600 * 3_600 + 8_640_184.812866) * centuries
    gmst = (seconds / 240) % 360
    ut = moment.hour + moment.minute / 60 + (moment.second + moment.microsecond / 1e6) / 3600
    return (ut + (raan_deg - gmst) / 15) % 24


def test_the_iss_drifts_west_and_through_every_local_time(api: TestClient) -> None:
    body = api.get("/v1/analysis/satellites/25544/drift").json()
    assert body["j2"]["raan_deg_per_day"] == pytest.approx(-4.954, abs=0.002)
    assert body["sgp4"]["raan_deg_per_day"] == pytest.approx(-4.957, abs=0.002)
    assert body["sgp4"]["deep_space"] is False
    assert body["j2"]["nodal_cycle_days"] == pytest.approx(72.7, abs=0.1)
    # J2 also changes the mean motion slightly (the mean anomaly's rate).
    assert body["j2"]["mean_motion_deg_per_day"] != body["j2"]["kepler_mean_motion_deg_per_day"]
    sun = body["sun"]
    assert sun["sun_synchronous"] is False
    assert sun["sun_deg_per_day"] == pytest.approx(0.9856, abs=1e-4)
    # Its node's local time runs back about 24 minutes a day: all hours in two months.
    assert sun["mltan_drift_min_per_day"] == pytest.approx(-23.77, abs=0.05)
    assert body["critical_inclination_deg"] == pytest.approx(63.435, abs=1e-3)
    assert body["mean_elements"]["inclination_deg"] == pytest.approx(51.6317, abs=1e-4)
    assert "J2 squared" in api.get("/openapi.json").text


@pytest.mark.parametrize(
    ("norad", "descending_node_hours", "tolerance_hours"),
    [
        (40697, 10.5, 5 / 60),  # Sentinel-2A: 10:30 mean local time, descending (ESA)
        (39084, 10.0, 15 / 60),  # Landsat 8: 10:00 ± 15 min, descending (USGS)
    ],
)
def test_sun_synchronous_satellites_keep_their_published_local_times(
    api: TestClient, norad: int, descending_node_hours: float, tolerance_hours: float
) -> None:
    body = api.get(f"/v1/analysis/satellites/{norad}/drift").json()
    sun = body["sun"]
    assert sun["sun_synchronous"] is True
    assert abs(sun["mltan_drift_min_per_day"]) < 0.5
    # Close to the inclination J2 alone asks for at this altitude (J4 accounts for the rest).
    assert sun["sun_synchronous_inclination_deg"] == pytest.approx(
        body["mean_elements"]["inclination_deg"], abs=0.05
    )
    descending = (sun["mltan_hours"] + 12) % 24
    assert descending == pytest.approx(descending_node_hours, abs=tolerance_hours)
    by_hand = _mltan_by_hand(body["element_set"]["epoch"], body["mean_elements"]["raan_deg"])
    assert sun["mltan_hours"] == pytest.approx(by_hand, abs=1 / 360)  # 10 s


def test_drift_errors(api: TestClient) -> None:
    missing = api.get("/v1/analysis/satellites/1/drift")
    assert missing.status_code == 404
    assert missing.json()["detail"][0]["type"] == "no_element_set"
