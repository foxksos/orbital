"""The analysis endpoints: position, ground track and passes for catalog satellites."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from test_catalog import FIXTURE, CelesTrak

from orbital.main import create_app

EPOCH = "2026-12-19T09:12:58Z"  # the ISS element set in the fixture


@pytest.fixture
def api(isolated_data_dir: Path) -> Iterator[TestClient]:
    celestrak = CelesTrak()
    celestrak.queue(FIXTURE)
    app = create_app(isolated_data_dir, transport=httpx.MockTransport(celestrak.handle))
    app.state.sleep = lambda _seconds: None
    with TestClient(app) as client:
        assert client.post("/v1/data/groups/stations/refresh").status_code == 200
        yield client


def test_where_the_iss_is(api: TestClient) -> None:
    body = api.get("/v1/analysis/satellites/25544/state", params={"at": EPOCH}).json()
    assert body["element_set"]["object_name"] == "ISS (ZARYA)"
    assert body["element_set"]["snapshot"]["fetch_id"] >= 1  # traces to a download
    assert body["age_days"] == pytest.approx(0, abs=1e-6)
    assert 400 < body["ground"]["height_km"] < 440
    assert abs(body["ground"]["lat_deg"]) < 1  # at its ascending node at this epoch
    assert body["speed_km_s"] == pytest.approx(7.66, abs=0.03)
    assert "SGP4" in body["model"]["propagator"]
    assert "astropy-iers-data" in body["model"]["earth_orientation"]


def test_a_ground_track(api: TestClient) -> None:
    body = api.get(
        "/v1/analysis/satellites/25544/track",
        params={"start": EPOCH, "minutes": 93, "step_s": 60},
    ).json()
    points = body["points"]
    assert len(points) == 94
    assert max(p["lat_deg"] for p in points) == pytest.approx(51.6, abs=0.3)
    assert datetime.fromisoformat(points[1]["time"]) > datetime.fromisoformat(points[0]["time"])
    too_many = api.get("/v1/analysis/satellites/25544/track", params={"minutes": 4000, "step_s": 5})
    assert too_many.status_code == 422


def test_passes_over_a_station(api: TestClient) -> None:
    body = api.get(
        "/v1/analysis/satellites/25544/passes",
        params={"lat": 51.4779, "lon": -0.0015, "height_m": 46, "days": 1, "start": EPOCH},
    ).json()
    assert body["station"] == {"lat_deg": 51.4779, "lon_deg": -0.0015, "height_m": 46.0}
    assert len(body["passes"]) >= 3
    first = body["passes"][0]
    assert first["rise"] < first["culmination"] < first["set"]
    assert first["rise"].endswith(("Z", "+00:00"))
    assert "." not in first["culmination"]  # found and reported to the second
    assert 10 <= first["max_elevation_deg"] <= 90
    assert 60 < first["duration_s"] < 700
    assert 0 < first["age_days"] < 1
    assert any("refraction" in note for note in body["notes"])


def test_errors(api: TestClient) -> None:
    missing = api.get("/v1/analysis/satellites/1/state")
    assert missing.status_code == 404
    assert missing.json()["detail"][0]["type"] == "no_element_set"
    assert (
        api.get("/v1/analysis/satellites/25544/state", params={"snapshot": 999}).status_code == 404
    )
    assert (
        api.get("/v1/analysis/satellites/25544/passes", params={"lat": 95, "lon": 0}).status_code
        == 422
    )
    assert api.get("/v1/analysis/satellites/0/state").status_code == 422
