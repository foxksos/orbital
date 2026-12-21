"""Figures for reports: each charted endpoint has a sibling ``…/figure`` (ADR 0012).

A figure endpoint takes its data endpoint's parameters, calls the same
function, and draws the result with Matplotlib, so the figure shows the
numbers the app shows. ``format`` chooses SVG (vector, for reports) or PNG
(200 dpi); where one endpoint feeds several charts, ``chart`` picks one.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Any, Final, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from matplotlib.figure import Figure

from orbital.analysis.passes import MAX_PASS_DAYS, MAX_TRACK_MINUTES
from orbital.api import analysis
from orbital.api.analysis import ElementSet, NoradId, SnapshotParam
from orbital.api.catalog import (
    CatalogQuery,
    SnapshotInfo,
    StatisticsResponse,
    catalog_scatter,
    catalog_statistics,
)
from orbital.api.guards import same_site_only
from orbital.api.sources import Database
from orbital.catalog.store import Filters
from orbital.figures import canvas, land, population, satellite
from orbital.figures.canvas import MEDIA_TYPES, Format

router = APIRouter(tags=["figures"], dependencies=[Depends(same_site_only)])

#: Matplotlib is not thread-safe (fonts are shared between figures): one figure at a time.
_drawing: Final = threading.Lock()

FormatParam = Annotated[
    Format, Query(alias="format", description="svg (vector, for reports) or png (200 dpi).")
]
ScopeParam = Annotated[
    Literal["low", "all"],
    Query(description="Altitude range: low orbits (100–2,000 km, linear) or all (log scale)."),
]
FIGURE_RESPONSES: Final[dict[int | str, dict[str, Any]]] = {
    200: {
        "content": {"image/svg+xml": {}, "image/png": {}},
        "description": "The figure, as an attachment.",
    }
}


def render(draw: Callable[[], Figure], fmt: Format) -> bytes:
    """Draw and render, under the lock."""
    with _drawing:
        return canvas.render(draw(), fmt)


def figure_response(draw: Callable[[], Figure], fmt: Format, stem: str) -> Response:
    """The figure as a download."""
    return Response(
        render(draw, fmt),
        media_type=MEDIA_TYPES[fmt],
        headers={"Content-Disposition": f'attachment; filename="{canvas.filename(stem, fmt)}"'},
    )


def _range(low: float | None, high: float | None, unit: str) -> str:
    if low is not None and high is not None:
        return f"{low:g}–{high:g}{unit}"
    return f"at least {low:g}{unit}" if low is not None else f"at most {high:g}{unit}"


def filters_text(f: Filters) -> str:
    """The table's filters in words, for a figure's source line."""
    parts: list[str] = []
    if f.regime:
        parts.append(f"regime {f.regime}")
    if f.inclination_min is not None or f.inclination_max is not None:
        parts.append("inclination " + _range(f.inclination_min, f.inclination_max, "°"))
    if f.altitude_min_km is not None:
        parts.append(f"mean perigee at least {f.altitude_min_km:g} km")
    if f.altitude_max_km is not None:
        parts.append(f"mean apogee at most {f.altitude_max_km:g} km")
    if f.max_age_days is not None:
        parts.append(f"element sets at most {f.max_age_days:g} days old")
    if f.q:
        parts.append(f"matching “{f.q}”")
    return "Filters: " + ("; ".join(parts) if parts else "none") + "."


def catalog_source(snapshot: SnapshotInfo, f: Filters) -> str:
    return (
        f"Data: CelesTrak group “{snapshot.group}”, snapshot {snapshot.id}, downloaded "
        f"{snapshot.downloaded_at:%Y-%m-%d %H:%M} UTC (download #{snapshot.fetch_id}). "
        f"{filters_text(f)} Mean altitude from SGP4's mean elements. Drawn by ORBITAL."
    )


PopulationChart = Literal["regimes", "inclination", "altitude"]


def population_figure(
    stats: StatisticsResponse, chart: PopulationChart, scope: population.Scope, source: str
) -> Figure:
    if chart == "regimes":
        return population.regimes(stats, source)
    if chart == "inclination":
        return population.inclination(stats, source)
    return population.altitude(stats, scope, source)


@router.get(
    "/v1/data/statistics/figure",
    operation_id="catalogStatisticsFigure",
    summary="A population chart as a figure: regimes, inclination or mean altitude",
    response_class=Response,
    responses=FIGURE_RESPONSES,
)
def statistics_figure(
    request: Request,
    conn: Database,
    query: CatalogQuery,
    chart: Annotated[PopulationChart, Query()],
    scope: ScopeParam = "low",
    fmt: FormatParam = "svg",
) -> Response:
    stats = catalog_statistics(request, conn, query)
    source = catalog_source(stats.snapshot, query.filters)
    stem = f"{stats.snapshot.group}-{chart}" + (f"-{scope}" if chart == "altitude" else "")
    return figure_response(lambda: population_figure(stats, chart, scope, source), fmt, stem)


@router.get(
    "/v1/data/scatter/figure",
    operation_id="catalogScatterFigure",
    summary="Inclination against mean altitude as a figure",
    response_class=Response,
    responses=FIGURE_RESPONSES,
)
def scatter_figure(
    request: Request,
    conn: Database,
    query: CatalogQuery,
    scope: ScopeParam = "low",
    fmt: FormatParam = "svg",
) -> Response:
    points = catalog_scatter(request, conn, query)
    source = catalog_source(points.snapshot, query.filters)
    return figure_response(
        lambda: population.scatter(points, scope, source),
        fmt,
        f"{points.snapshot.group}-scatter-{scope}",
    )


# ---------------------------------------------------------------- one satellite

UtcParam = Annotated[datetime | None, Query(description="UTC (default: now).")]


def element_set_source(es: ElementSet, role: str = "") -> str:
    snap = es.snapshot
    return (
        f"{role}{es.object_name} (NORAD {es.norad_id}): element set of "
        f"{es.epoch:%Y-%m-%d %H:%M} UTC from CelesTrak group “{snap.group}”, snapshot "
        f"{snap.id}, downloaded {snap.downloaded_at:%Y-%m-%d %H:%M} UTC "
        f"(download #{snap.fetch_id})."
    )


MODEL_SOURCE: Final = "SGP4 (WGS-72, TEME); Earth orientation from Astropy's bundled IERS data."


# What each figure's source line says (reports draw with the same words).


def track_source(data: analysis.TrackResponse, chart: Literal["map", "height"]) -> str:
    source = f"{element_set_source(data.element_set)} {MODEL_SOURCE}"
    return f"{source} {land.SOURCE}" if chart == "map" else source


def passes_source(data: analysis.PassesResponse) -> str:
    return (
        f"{element_set_source(data.element_set)} {MODEL_SOURCE} Elevations are geometric "
        "(no refraction)."
    )


def drift_source(data: analysis.DriftResponse) -> str:
    return (
        f"{element_set_source(data.element_set)} First-order secular J2 rates (closed form) at "
        "SGP4's Brouwer mean semi-major axis and eccentricity."
    )


def transfer_source(data: analysis.LambertResponse) -> str:
    return (
        f"{element_set_source(data.from_element_set, 'From ')} "
        f"{element_set_source(data.to_element_set, 'To ')} Positions by SGP4; arcs by Izzo's "
        "Lambert solver (aerospace-mcp), two-body."
    )


@router.get(
    "/v1/analysis/satellites/{norad_id}/track/figure",
    operation_id="satelliteTrackFigure",
    summary="The ground track as a figure: on a map, or its height over time",
    response_class=Response,
    responses=FIGURE_RESPONSES,
)
def track_figure(
    norad_id: NoradId,
    request: Request,
    conn: Database,
    chart: Annotated[Literal["map", "height"], Query()] = "map",
    start: UtcParam = None,
    minutes: Annotated[float, Query(gt=0, le=MAX_TRACK_MINUTES)] = 180.0,
    step_s: Annotated[float, Query(ge=5, le=600)] = 30.0,
    now: Annotated[
        datetime | None,
        Query(description="Mark the satellite here and fade the track before it, as the app."),
    ] = None,
    station_lat: Annotated[float | None, Query(ge=-90, le=90)] = None,
    station_lon: Annotated[float | None, Query(ge=-180, le=180)] = None,
    snapshot: SnapshotParam = None,
    fmt: FormatParam = "svg",
) -> Response:
    data = analysis.track(norad_id, request, conn, start, minutes, step_s, snapshot)
    here = analysis.state(norad_id, request, conn, now, snapshot).ground if now else None
    station = (
        (station_lat, station_lon) if station_lat is not None and station_lon is not None else None
    )
    source = track_source(data, chart)

    def draw() -> Figure:
        if chart == "map":
            return satellite.ground_track(data, here, station, source)
        return satellite.height(data, here, source)

    return figure_response(draw, fmt, f"{norad_id}-{'track' if chart == 'map' else 'height'}")


@router.get(
    "/v1/analysis/satellites/{norad_id}/passes/figure",
    operation_id="satellitePassesFigure",
    summary="Passes over a ground station as a figure: the highest elevation of each",
    response_class=Response,
    responses=FIGURE_RESPONSES,
)
def passes_figure(
    norad_id: NoradId,
    request: Request,
    conn: Database,
    lat: Annotated[float, Query(ge=-90, le=90, description="Degrees, north positive.")],
    lon: Annotated[float, Query(ge=-180, le=180, description="Degrees, east positive.")],
    height_m: Annotated[float, Query(ge=-500, le=9_000)] = 0.0,
    min_elevation: Annotated[float, Query(ge=0, le=89)] = 10.0,
    days: Annotated[float, Query(gt=0, le=MAX_PASS_DAYS)] = 2.0,
    start: UtcParam = None,
    snapshot: SnapshotParam = None,
    fmt: FormatParam = "svg",
) -> Response:
    data = analysis.passes(
        norad_id, request, conn, lat, lon, height_m, min_elevation, days, start, snapshot
    )
    source = passes_source(data)
    return figure_response(lambda: satellite.passes(data, source), fmt, f"{norad_id}-passes")


@router.get(
    "/v1/analysis/satellites/{norad_id}/drift/figure",
    operation_id="satelliteDriftFigure",
    summary="J2's rates against inclination as a figure, this orbit marked",
    response_class=Response,
    responses=FIGURE_RESPONSES,
)
def drift_figure(
    norad_id: NoradId,
    request: Request,
    conn: Database,
    snapshot: SnapshotParam = None,
    fmt: FormatParam = "svg",
) -> Response:
    data = analysis.drift(norad_id, request, conn, snapshot)
    source = drift_source(data)
    return figure_response(lambda: satellite.drift(data, source), fmt, f"{norad_id}-drift")


@router.get(
    "/v1/analysis/satellites/{norad_id}/transfer/figure",
    operation_id="satelliteTransferFigure",
    summary="Δv to reach another satellite against flight time, as a figure",
    response_class=Response,
    responses=FIGURE_RESPONSES,
)
def transfer_figure(
    norad_id: NoradId,
    request: Request,
    conn: Database,
    to: Annotated[int, Query(ge=1, le=999_999_999, description="The target's NORAD number.")],
    depart: UtcParam = None,
    tof_min_s: Annotated[float | None, Query(gt=0, le=analysis.MAX_TOF_S)] = None,
    tof_max_s: Annotated[float | None, Query(gt=0, le=analysis.MAX_TOF_S)] = None,
    steps: Annotated[int, Query(ge=2, le=240)] = 96,
    fmt: FormatParam = "svg",
) -> Response:
    data = analysis.transfer(norad_id, request, conn, to, depart, tof_min_s, tof_max_s, steps)
    source = transfer_source(data)
    return figure_response(
        lambda: satellite.transfer(data, source), fmt, f"{norad_id}-to-{to}-transfer"
    )
