"""Report figures (ADR 0012): drawn from the API's own results, in the light steps of the
shared palette, the same bytes for the same inputs."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from matplotlib.collections import LineCollection
from matplotlib.figure import Figure
from test_catalog import FIXTURE, CelesTrak

from orbital.api.analysis import DriftResponse, LambertResponse, PassesResponse, TrackResponse
from orbital.api.catalog import ScatterResponse, StatisticsResponse
from orbital.core import j2
from orbital.figures import canvas, marks, population, satellite, style
from orbital.figures.land import land_path
from orbital.main import create_app

PALETTE = json.loads(
    (Path(__file__).resolve().parents[3] / "packages" / "golden" / "palette.json").read_text()
)
EPOCH = "2026-12-19T09:12:58Z"  # the ISS element set in the fixture
ISS = "/v1/analysis/satellites/25544"


@pytest.fixture
def api(isolated_data_dir: Path) -> Iterator[TestClient]:
    celestrak = CelesTrak()
    celestrak.queue(FIXTURE)
    app = create_app(isolated_data_dir, transport=httpx.MockTransport(celestrak.handle))
    app.state.sleep = lambda _seconds: None
    with TestClient(app) as client:
        assert client.post("/v1/data/groups/stations/refresh").status_code == 200
        yield client


def texts(fig: Figure) -> list[str]:
    """Every piece of text the figure draws: page text, annotations and tick labels."""
    found = [t.get_text() for t in fig.texts]
    for ax in fig.axes:
        found += [t.get_text() for t in ax.texts]
        fig.canvas.draw()
        found += [t.get_text() for t in ax.get_xticklabels() + ax.get_yticklabels()]
        found.append(ax.xaxis.get_offset_text().get_text())
    return found


def joined(fig: Figure) -> str:
    """The page's text as read: wrapped lines joined with spaces."""
    return " ".join(texts(fig))


# ---------------------------------------------------------------- style


def test_the_figure_palette_is_the_shared_one() -> None:
    assert tuple(slot["light"] for slot in PALETTE["categorical"]) == style.SERIES
    chrome = PALETTE["light_chrome"]
    assert (
        chrome["surface"],
        chrome["ink_primary"],
        chrome["ink_secondary"],
        chrome["gridline"],
        chrome["axis"],
    ) == (style.SURFACE, style.INK, style.INK_SECONDARY, style.GRIDLINE, style.AXIS)


def test_a_bar_is_square_at_its_baseline_and_round_at_its_end() -> None:
    path = marks.bar_path(0, 100, 10, 30, 4, horizontal=False)
    vertices = [tuple(v) for v in path.vertices]
    assert vertices[0] == (10, 0)
    assert (30, 0) in vertices
    assert (10, 96) in vertices
    assert (14, 100) in vertices
    narrow = marks.bar_path(0, 100, 10, 12, 4, horizontal=False)
    assert (11, 100) in [tuple(v) for v in narrow.vertices]  # never more than half the width
    short = marks.bar_path(0, 2, 10, 30, 4, horizontal=False)
    assert (10, 0) in [tuple(v) for v in short.vertices]  # never more than the height
    sideways = marks.bar_path(0, 100, 10, 30, 4, horizontal=True)
    assert np.allclose(sideways.vertices, path.vertices[:, ::-1])
    sliver = marks.bar_path(0, 10, 5, 5.2, 4, horizontal=False)
    assert np.ptp(sliver.vertices[:, 0]) == pytest.approx(1.0)  # one pixel, still drawn


def test_ticks_are_round_numbers() -> None:
    assert marks.log_ticks(100, 1_000) == [100, 200, 500, 1_000]
    assert marks.log_ticks(10_400, 56_000) == [20_000, 40_000]  # too narrow: linear steps
    assert population.nice_ticks(1) == [0, 1]  # counts: never half an object
    assert population.nice_ticks(2) == [0, 1, 2]
    assert [marks.decimals(s) for s in (5, 2.5, 0.2, 0.005)] == [0, 1, 1, 3]
    assert population.nice_ticks(5_073) == [0, 2_000, 4_000, 6_000]
    assert population.compact(25_000, True) == "25K"
    assert population.compact(2_500, False) == "2,500"
    assert marks.number(-1234.5, 1) == "−1,234.5"


def test_land_is_natural_earth_with_its_holes() -> None:
    path = land_path()
    rings = int(np.count_nonzero(path.codes == path.MOVETO))
    assert rings == 128  # 127 polygons, one with a hole
    lon, lat = path.vertices[:, 0], path.vertices[:, 1]
    assert lon.min() >= -180
    assert lon.max() <= 180
    assert lat.min() >= -90
    assert lat.max() <= 84


# ---------------------------------------------------------------- files


def _fixed_figure() -> Figure:
    fig, ax = canvas.page(canvas.Page("A figure", "Its subtitle", "Its source", "x", "y"))
    marks.bars(ax, [0, 1, 2, 3], [3, 1, 2])
    ax.set_xlim(0, 3)
    ax.set_ylim(0, 3)
    return fig


def test_the_same_figure_is_the_same_file_in_any_process() -> None:
    here = {fmt: canvas.render(_fixed_figure(), fmt) for fmt in ("svg", "png")}
    assert canvas.render(_fixed_figure(), "svg") == here["svg"]
    script = (
        "import sys, hashlib; sys.path.insert(0, sys.argv[1]);"
        "from test_figures import _fixed_figure; from orbital.figures import canvas;"
        "print(*(hashlib.sha256(canvas.render(_fixed_figure(), f)).hexdigest() "
        "for f in ('svg', 'png')))"
    )
    elsewhere = subprocess.run(
        [sys.executable, "-c", script, str(Path(__file__).parent)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    assert elsewhere == [hashlib.sha256(here[f]).hexdigest() for f in ("svg", "png")]
    assert b"<dc:date>" not in here["svg"]


def test_file_names_are_plain() -> None:
    assert canvas.filename("stations-altitude-low", "svg") == "orbital-stations-altitude-low.svg"
    assert canvas.filename("ISS (ZARYA) / track", "png") == "orbital-iss-zarya-track.png"


# ---------------------------------------------------------------- population


@pytest.mark.parametrize(
    ("chart", "scope", "name"),
    [
        ("regimes", "low", "orbital-stations-regimes"),
        ("inclination", "low", "orbital-stations-inclination"),
        ("altitude", "low", "orbital-stations-altitude-low"),
        ("altitude", "all", "orbital-stations-altitude-all"),
    ],
)
def test_population_figures(api: TestClient, chart: str, scope: str, name: str) -> None:
    params = {"group": "stations", "chart": chart, "scope": scope}
    svg = api.get("/v1/data/statistics/figure", params=params)
    assert svg.status_code == 200
    assert svg.headers["content-type"] == "image/svg+xml"
    assert svg.headers["content-disposition"] == f'attachment; filename="{name}.svg"'
    ElementTree.fromstring(svg.content)  # well formed
    assert "#257de0" in svg.text  # slot 1, light step
    assert "#338ced" not in svg.text  # never the app's dark step
    png = api.get("/v1/data/statistics/figure", params={**params, "format": "png"})
    assert png.headers["content-type"] == "image/png"
    assert png.content.startswith(b"\x89PNG")
    assert api.get("/v1/data/statistics/figure", params=params).content == svg.content


def test_population_figures_refuse_what_they_cannot_draw(api: TestClient) -> None:
    base = {"group": "stations"}
    assert api.get("/v1/data/statistics/figure", params=base).status_code == 422  # no chart
    bad = {**base, "chart": "regimes", "format": "pdf"}
    assert api.get("/v1/data/statistics/figure", params=bad).status_code == 422
    assert api.get("/v1/data/scatter/figure", params={"group": "gnss"}).status_code == 404
    cross = api.get(
        "/v1/data/scatter/figure", params=base, headers={"sec-fetch-site": "cross-site"}
    )
    assert cross.status_code == 403


def test_the_scatter_counts_what_the_table_counts(api: TestClient) -> None:
    for filters in ({}, {"q": "CSS"}, {"inclination_min": 45}):
        params = {"group": "stations", **filters}
        table = api.get("/v1/data/satellites", params=params).json()
        body = api.get("/v1/data/scatter", params=params).json()
        assert body["total"] == table["total"] == len(body["norad_id"]) + body["unknown"]
        assert body["norad_id"] == sorted(body["norad_id"])
        assert len(body["object_name"]) == len(body["inclination_deg"]) == len(body["norad_id"])
    body = api.get("/v1/data/scatter", params={"group": "stations"}).json()
    points = list(zip(body["inclination_deg"], body["mean_altitude_km"], strict=True))
    counts = [c["count"] for c in body["densest_low"]]
    assert counts == sorted(counts, reverse=True)
    for cell in body["densest_low"]:
        inside = [
            p
            for p in points
            if cell["inclination_min_deg"] <= p[0] < cell["inclination_max_deg"]
            and cell["altitude_min_km"] <= p[1] < cell["altitude_max_km"]
        ]
        assert len(inside) == cell["count"]
    assert sum(c["count"] for c in body["densest_all"]) <= body["total"]


def test_the_scatter_figure_says_what_it_shows(api: TestClient) -> None:
    body = ScatterResponse.model_validate(
        api.get("/v1/data/scatter", params={"group": "stations"}).json()
    )
    fig = population.scatter(body, "low", "the source")
    words = joined(fig)
    assert f"{len(body.norad_id)} objects, each a dot" in words
    cell = body.densest_low[0]
    assert f"Most crowded (outlined): {cell.count} objects at" in words
    assert "the source" in words
    dots = fig.axes[0].collections[0]
    assert len(dots.get_offsets()) == len(body.norad_id)
    response = api.get("/v1/data/scatter/figure", params={"group": "stations", "scope": "all"})
    assert response.status_code == 200
    assert response.headers["content-disposition"].endswith('orbital-stations-scatter-all.svg"')


def test_histogram_figures_draw_the_served_counts(api: TestClient) -> None:
    stats = StatisticsResponse.model_validate(
        api.get("/v1/data/statistics", params={"group": "stations"}).json()
    )
    fig = population.inclination(stats, "the source")
    bars = [p for p in fig.axes[0].patches if isinstance(p, marks.RoundedBar)]
    assert len(bars) == sum(1 for n in stats.inclination.counts if n > 0)
    regimes = population.regimes(stats, "the source")
    assert [str(r.count) for r in stats.regimes] == [t.get_text() for t in regimes.axes[0].texts]


# ---------------------------------------------------------------- one satellite


def test_satellite_figures(api: TestClient) -> None:
    track = {"start": EPOCH, "minutes": 276, "step_s": 60}
    station = {"station_lat": 51.4779, "station_lon": -0.0015}
    requests: list[tuple[str, dict[str, Any], str]] = [
        ("/track/figure", {**track, "now": "2026-12-19T10:00:00Z", **station}, "25544-track"),
        ("/track/figure", {**track, "chart": "height"}, "25544-height"),
        ("/passes/figure", {"lat": 51.4779, "lon": -0.0015, "start": EPOCH}, "25544-passes"),
        ("/drift/figure", {}, "25544-drift"),
        ("/transfer/figure", {"to": 48274, "depart": EPOCH, "steps": 24}, "25544-to-48274"),
    ]
    for path, params, stem in requests:
        for fmt in ("svg", "png"):
            response = api.get(ISS + path, params={**params, "format": fmt})
            assert response.status_code == 200, (path, response.text)
            assert response.headers["content-disposition"].startswith(
                f'attachment; filename="orbital-{stem}'
            )
            if fmt == "svg":
                ElementTree.fromstring(response.content)
            else:
                assert response.content.startswith(b"\x89PNG")
    assert api.get("/v1/analysis/satellites/1/drift/figure").status_code == 404
    assert api.get(ISS + "/transfer/figure", params={"to": 25544}).status_code == 422


def test_the_track_figures_show_the_track(api: TestClient) -> None:
    params = {"start": EPOCH, "minutes": 93, "step_s": 60}
    data = TrackResponse.model_validate(api.get(ISS + "/track", params=params).json())
    now = data.points[40]
    fig = satellite.ground_track(data, now, (51.4779, -0.0015), "the source")
    words = joined(fig)
    assert f"now, {now.time:%H:%M} UTC" in words
    assert "station" in words
    drawn = sum(len(line.get_xdata()) for line in fig.axes[0].get_lines()[:-2])
    assert drawn >= len(data.points)  # every point, the one at "now" in both halves
    heights = satellite.height(data, None, "the source")
    lowest = min(p.height_km for p in data.points)
    assert f"lowest {marks.number(lowest, 1)} km" in joined(heights)
    assert "UTC" in joined(heights)


def test_the_passes_figure_shows_each_pass(api: TestClient) -> None:
    params = {"lat": 51.4779, "lon": -0.0015, "days": 1, "start": EPOCH}
    data = PassesResponse.model_validate(api.get(ISS + "/passes", params=params).json())
    fig = satellite.passes(data, "the source")
    stems = [c for c in fig.axes[0].collections if isinstance(c, LineCollection)]
    assert len(stems[0].get_segments()) == len(data.passes)
    best = max(data.passes, key=lambda p: p.max_elevation_deg)
    assert f"highest {best.max_elevation_deg:.0f}°" in joined(fig)
    assert f"{len(data.passes)} passes above 10°" in joined(fig)
    always = data.model_copy(
        update={"passes": [data.passes[0].model_copy(update={"rise": None, "set": None})]}
    )
    assert "1 pass above 10°, up for the whole window" in joined(satellite.passes(always, "s"))
    first = data.passes[0].model_copy(update={"rise": None})
    cut = data.model_copy(update={"passes": [first, *data.passes[1:]]})
    assert "1 cut by the window's start or end" in joined(satellite.passes(cut, "s"))
    empty = data.model_copy(update={"passes": []})
    assert "No passes above 10° in these 1 days." in joined(satellite.passes(empty, "s"))


def test_drift_curves_cross_where_the_table_says(api: TestClient) -> None:
    body = api.get(ISS + "/drift").json()
    curves = body["curves"]
    x = np.asarray(curves["inclination_deg"])
    node = np.asarray(curves["raan_deg_per_day"])
    perigee = np.asarray(curves["arg_perigee_deg_per_day"])
    assert x.tolist() == [float(i) for i in range(181)]
    i = body["mean_elements"]["inclination_deg"]
    assert np.interp(i, x, node) == pytest.approx(body["j2"]["raan_deg_per_day"], abs=0.01)
    sso = body["sun"]["sun_synchronous_inclination_deg"]
    assert np.interp(sso, x, node) == pytest.approx(body["sun"]["sun_deg_per_day"], abs=0.01)
    assert np.interp(j2.CRITICAL_INCLINATION_DEG, x, perigee) == pytest.approx(0, abs=0.02)
    fig = satellite.drift(DriftResponse.model_validate(body), "the source")
    words = joined(fig)
    assert f"this orbit, {i:.2f}°" in words
    assert "sun-synchronous, +0.9856 °/day" in words
    assert "node" in words
    assert "perigee" in words


def test_slow_drift_gets_ticks_that_differ(api: TestClient) -> None:
    """A geostationary orbit's rates are hundredths of a degree a day."""
    body = api.get(ISS + "/drift").json()
    for name in ("raan_deg_per_day", "arg_perigee_deg_per_day"):
        body["curves"][name] = [v / 500 for v in body["curves"][name]]
        body["j2"][name] /= 500
    body["sun"]["sun_synchronous_inclination_deg"] = None
    fig = satellite.drift(DriftResponse.model_validate(body), "the source")
    fig.canvas.draw()
    labels = [t.get_text() for t in fig.axes[0].get_yticklabels()]
    assert len(set(labels)) == len(labels) > 3


def test_dollar_signs_are_text(api: TestClient) -> None:
    for q in ("$^$", "$\\x$", "a$b$c"):
        params = {"group": "stations", "chart": "regimes", "q": q}
        assert api.get("/v1/data/statistics/figure", params=params).status_code == 200


def test_the_transfer_figure_marks_the_least_dv(api: TestClient) -> None:
    params = {"to": 48274, "depart": EPOCH, "steps": 24}
    data = LambertResponse.model_validate(api.get(ISS + "/transfer", params=params).json())
    fig = satellite.transfer(data, "the source")
    assert data.best is not None
    assert f"least Δv {marks.number(data.best.delta_v_ms, 1)} m/s" in joined(fig)
    drawn = {round(float(v), 6) for line in fig.axes[0].get_lines() for v in line.get_ydata()}
    assert {round(p.delta_v_ms, 6) for p in data.points} <= drawn
    assert satellite.lon_label(-120) == "120°W"
    assert satellite.lat_label(-30) == "30°S"
