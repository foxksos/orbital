"""Population statistics: every count adds up to the catalog table's own."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st
from test_catalog import FIXTURE, MIXED, CelesTrak, _snapshot

from orbital.catalog.gp import parse_omm_csv
from orbital.catalog.statistics import (
    ALTITUDE_LOG_EDGES,
    ALTITUDE_LOW_EDGES,
    INCLINATION_EDGES,
    histogram,
    population,
)
from orbital.catalog.store import Catalog, Filters
from orbital.main import create_app
from orbital.storage.db import open_database

EPOCH = datetime.fromisoformat("2026-12-19T12:00:00+00:00").timestamp()


def test_histogram_bins_and_what_falls_outside() -> None:
    h = histogram([0.5, 1.0, 1.5, 2.0, 3.0, -1.0, 7.0, None], (0.0, 1.0, 2.0, 3.0))
    assert h.counts == (1, 2, 2)  # [0, 1), [1, 2), [2, 3] with 3 itself in the last bin
    assert (h.below, h.above, h.unknown) == (1, 1, 1)
    assert h.total == 8


@given(
    st.lists(st.one_of(st.none(), st.floats(-1e7, 1e7, allow_nan=False)), max_size=200),
    st.lists(st.floats(-1e6, 1e6, allow_nan=False), min_size=2, max_size=30, unique=True),
)
def test_a_histogram_never_loses_an_object(values: list[float | None], edges: list[float]) -> None:
    assert histogram(values, sorted(edges)).total == len(values)


def test_the_bins() -> None:
    assert (ALTITUDE_LOW_EDGES[0], ALTITUDE_LOW_EDGES[-1]) == (100, 2_000)
    assert (ALTITUDE_LOG_EDGES[0], ALTITUDE_LOG_EDGES[-1]) == (100, 1_000_000)
    assert ALTITUDE_LOG_EDGES[10] == 1_000  # ten bins per decade
    every_two_degrees = tuple(float(d) for d in range(0, 181, 2))
    assert every_two_degrees == INCLINATION_EDGES


@pytest.fixture
def catalog(tmp_path: Path) -> Catalog:
    return Catalog(open_database(tmp_path), tmp_path)


def test_the_population_of_a_snapshot(catalog: Catalog) -> None:
    snapshot = _snapshot(catalog, parse_omm_csv(MIXED))
    p = population(catalog, snapshot, now=EPOCH + 86_400)
    assert p.total == 6
    # One of each regime, and the element set SGP4 refused has none.
    assert p.regimes == {"LEO": 1, "MEO": 1, "GEO": 1, "HEO": 1, "Other": 1, "Unknown": 1}
    for h in (p.altitude_low, p.altitude, p.inclination):
        assert h.total == p.total
    # Only the ISS is low; the refused one has no altitude.
    assert sum(p.altitude_low.counts) == 1
    assert (p.altitude_low.above, p.altitude_low.unknown) == (4, 1)
    iss_bin = p.altitude_low.counts.index(1)
    assert ALTITUDE_LOW_EDGES[iss_bin] == 400  # mean altitude about 417 km
    assert sum(p.altitude.counts) == 5
    # The ISS (51.63 deg) and the refused element set (51.0 deg) share a bin.
    assert p.inclination.counts[25] == 2
    assert p.inclination.counts[0] == 1  # the GEO satellite, 0.05 deg
    assert p.median_altitude_km is not None
    assert 20_000 < p.median_altitude_km < 21_000
    assert p.stale == 0
    assert population(catalog, snapshot, now=EPOCH + 4 * 86_400).stale == 6


@pytest.mark.parametrize(
    "filters",
    [
        Filters(),
        Filters(regime="LEO"),
        Filters(regime="Unknown"),
        Filters(inclination_min=50, inclination_max=60),
        Filters(altitude_min_km=10_000),
        Filters(q="GPS"),
    ],
)
def test_statistics_count_what_the_table_counts(catalog: Catalog, filters: Filters) -> None:
    snapshot = _snapshot(catalog, parse_omm_csv(MIXED))
    _, total = catalog.query(snapshot, filters, now=EPOCH)
    p = population(catalog, snapshot, filters, now=EPOCH)
    assert p.total == total
    assert sum(p.regimes.values()) == total
    assert p.altitude.total == p.altitude_low.total == p.inclination.total == total


# ---------------------------------------------------------------- the endpoint


@pytest.fixture
def api(isolated_data_dir: Path) -> Iterator[TestClient]:
    celestrak = CelesTrak()
    celestrak.queue(FIXTURE)
    app = create_app(isolated_data_dir, transport=httpx.MockTransport(celestrak.handle))
    app.state.sleep = lambda _seconds: None
    with TestClient(app) as client:
        assert client.post("/v1/data/groups/stations/refresh").status_code == 200
        yield client


@pytest.mark.parametrize("params", [{}, {"regime": "LEO"}, {"q": "ISS"}, {"inclination_min": 52}])
def test_the_statistics_endpoint_adds_up(api: TestClient, params: dict[str, object]) -> None:
    query = {"group": "stations", **params}
    table = api.get("/v1/data/satellites", params=query).json()
    body = api.get("/v1/data/statistics", params=query).json()
    assert body["total"] == table["total"]
    assert [r["regime"] for r in body["regimes"]] == [
        "LEO",
        "MEO",
        "GEO",
        "HEO",
        "Other",
        "Unknown",
    ]
    assert sum(r["count"] for r in body["regimes"]) == body["total"]
    for name in ("altitude_low", "altitude", "inclination"):
        h = body[name]
        assert len(h["edges"]) == len(h["counts"]) + 1
        assert sum(h["counts"]) + h["below"] + h["above"] + h["unknown"] == body["total"]
    assert body["snapshot"]["group"] == "stations"
    assert body["altitude"]["scale"] == "log"
    assert "Mean altitude" in body["model"]


def test_statistics_need_a_snapshot(api: TestClient) -> None:
    missing = api.get("/v1/data/statistics", params={"group": "active"})
    assert missing.status_code == 404
    assert missing.json()["detail"][0]["type"] == "no_snapshot"
