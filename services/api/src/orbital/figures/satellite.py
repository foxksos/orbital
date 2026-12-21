"""Figures of one catalog satellite, drawn from the API's own results: its ground track on a
map, its height over time, its passes over a station, how J2 turns its orbit, and the Δv to
reach another satellite (Lambert)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Final

import numpy as np
from matplotlib.figure import Figure
from matplotlib.patches import PathPatch
from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator

from orbital.figures import marks, style
from orbital.figures.canvas import Page, page
from orbital.figures.land import land_path

if TYPE_CHECKING:
    from orbital.api.analysis import (
        DriftResponse,
        GroundPoint,
        LambertPoint,
        LambertResponse,
        PassesResponse,
        TrackResponse,
    )

LON_TICKS: Final = (-180.0, -120.0, -60.0, 0.0, 60.0, 120.0, 180.0)
LAT_TICKS: Final = (-90.0, -60.0, -30.0, 0.0, 30.0, 60.0, 90.0)


def lon_label(lon: float) -> str:
    if lon == 0 or abs(lon) == 180:
        return f"{abs(lon):.0f}°"
    return f"{abs(lon):.0f}°{'W' if lon < 0 else 'E'}"


def lat_label(lat: float) -> str:
    return "0°" if lat == 0 else f"{abs(lat):.0f}°{'S' if lat < 0 else 'N'}"


def latlon(lat: float, lon: float) -> str:
    return f"{abs(lat):.2f}°{'S' if lat < 0 else 'N'}, {abs(lon):.2f}°{'W' if lon < 0 else 'E'}"


def when(t: datetime) -> str:
    return f"{t.astimezone(UTC):%Y-%m-%d %H:%M} UTC"


def runs_across_antimeridian(points: Sequence[GroundPoint]) -> list[list[GroundPoint]]:
    """Consecutive points, split where the track wraps from +180° to -180° (or back)."""
    runs: list[list[GroundPoint]] = []
    run: list[GroundPoint] = []
    for p in points:
        if run and abs(p.lon_deg - run[-1].lon_deg) > 180:
            runs.append(run)
            run = []
        run.append(p)
    if run:
        runs.append(run)
    return runs


def _window(track: TrackResponse) -> str:
    end = track.points[-1].time if track.points else track.start
    hours = (end - track.start).total_seconds() / 3_600
    return f"{hours:.1f} h from {when(track.start)}, a point every {track.step_s:g} s"


def ground_track(
    track: TrackResponse,
    now: GroundPoint | None,
    station: tuple[float, float] | None,
    source: str,
    mark: str = "now",
) -> Figure:
    """The sub-satellite points on a map: before ``now`` faded, after it in full."""
    name = track.element_set.object_name
    faded = f"; the faded line is before {now.time.astimezone(UTC):%H:%M} UTC" if now else ""
    fig, ax = page(
        Page(
            title="Ground track",
            subtitle=f"Where {name} passes overhead: {_window(track)}, by SGP4{faded}",
            source=source,
        ),
        plot_height_in=(style.WIDTH_IN - 0.55 - 0.2) / 2,
        left_in=0.55,
        right_in=0.2,
    )
    ax.set_xlim(-180, 180)
    ax.set_ylim(-90, 90)
    ax.grid(True, axis="both")
    ax.spines["bottom"].set_visible(False)
    ax.xaxis.set_major_locator(FixedLocator(list(LON_TICKS)))
    ax.yaxis.set_major_locator(FixedLocator(list(LAT_TICKS)))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _pos: lon_label(v)))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _pos: lat_label(v)))
    ax.add_patch(PathPatch(land_path(), facecolor=style.LAND, edgecolor="none", zorder=1))

    cut = now.time if now else None
    before = [p for p in track.points if cut is not None and p.time <= cut]
    after = [p for p in track.points if cut is None or p.time >= cut]
    for part, alpha in ((before, 0.4), (after, 1.0)):
        for run in runs_across_antimeridian(part):
            ax.plot(
                [p.lon_deg for p in run],
                [p.lat_deg for p in run],
                color=style.SERIES[0],
                alpha=alpha,
                zorder=3,
            )
    if station is not None:
        lat, lon = station
        ax.plot(
            [lon],
            [lat],
            linestyle="none",
            marker="D",
            markersize=6.5,
            markerfacecolor=style.INK,
            markeredgecolor=style.SURFACE,
            markeredgewidth=style.RING_PT,
            zorder=5,
        )
        ax.annotate(
            "station",
            (lon, lat),
            xytext=(7, -3),
            textcoords="offset points",
            fontsize=8,
            color=style.INK,
            va="top",
            bbox=marks.LABEL_BOX,
            zorder=6,
        )
    if now is not None:
        marks.dots(ax, [now.lon_deg], [now.lat_deg], zorder=6)
        # Below the dot, where the track (which peaks at the inclination) rarely runs.
        ax.annotate(
            f"{mark}, {now.time.astimezone(UTC):%H:%M} UTC",
            (now.lon_deg, now.lat_deg),
            xytext=(0, -9),
            textcoords="offset points",
            ha="center",
            fontsize=8,
            color=style.INK,
            va="top",
            bbox=marks.LABEL_BOX,
            zorder=7,
        )
    return fig


def height(track: TrackResponse, now: GroundPoint | None, source: str, mark: str = "now") -> Figure:
    """Height above the ellipsoid against time, its lowest and highest points labeled."""
    name = track.element_set.object_name
    fig, ax = page(
        Page(
            title="Height over time",
            subtitle=f"{name} above the WGS-84 ellipsoid: {_window(track)}, by SGP4",
            source=source,
            y_title="height, km",
        ),
    )
    t = marks.times([p.time for p in track.points])
    h = np.asarray([p.height_km for p in track.points], dtype=np.float64)
    span = (t[-1] - t[0]) if len(t) else 0.0
    marks.utc_axis(ax, float(span))
    ax.plot(t, h, color=style.SERIES[0], zorder=3)
    if len(h):
        ax.set_xlim(t[0], t[-1])
        lo, hi = float(h.min()), float(h.max())
        span = max(hi - lo, 1.0)
        ax.set_ylim(lo - 0.12 * span, hi + 0.18 * span)
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _pos: marks.number(v)))
        k_lo, k_hi = int(np.argmin(h)), int(np.argmax(h))
        marks.dots(ax, [t[k_lo], t[k_hi]], [lo, hi])
        for k, text, dy in ((k_lo, "lowest", -9), (k_hi, "highest", 9)):
            ax.annotate(
                f"{text} {marks.number(float(h[k]), 1)} km",
                (t[k], float(h[k])),
                xytext=(0, dy),
                textcoords="offset points",
                ha="center",
                va="top" if dy < 0 else "bottom",
                fontsize=7.5,
                color=style.INK,
            )
    if now is not None:
        marks.reference_x(ax, float(marks.times([now.time])[0]), mark)
    return fig


def passes(data: PassesResponse, source: str) -> Figure:
    """Each pass as a stem from the threshold to its highest elevation, at its culmination."""
    station = data.station
    n = len(data.passes)
    # A pass the window cuts (a geostationary satellite's is the whole window) is no brief one.
    whole = sum(1 for p in data.passes if p.rise is None and p.set is None)
    cut = sum(1 for p in data.passes if (p.rise is None) != (p.set is None))
    if whole and n == 1:
        cut_text = ", up for the whole window"
    elif whole or cut:
        cut_text = f"; {whole + cut} cut by the window's start or end"
    else:
        cut_text = ""
    fig, ax = page(
        Page(
            title="Passes over the ground station",
            subtitle=(
                "The highest elevation of each pass over "
                f"{latlon(station.lat_deg, station.lon_deg)}"
                f" ({station.height_m:g} m), {data.days:g} days from {when(data.start)}: "
                f"{n} pass{'es' if n != 1 else ''} above {data.min_elevation_deg:g}°{cut_text}, "
                "by SGP4"
            ),
            source=source,
            y_title="highest elevation, °",
        ),
    )
    start = data.start
    end = start + timedelta(days=data.days)
    marks.utc_axis(ax, data.days)
    ax.set_xlim(*marks.times([start, end]))
    ax.set_ylim(0, 90)
    ax.yaxis.set_major_locator(FixedLocator([0.0, 15.0, 30.0, 45.0, 60.0, 75.0, 90.0]))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _pos: f"{v:.0f}°"))
    marks.reference_y(ax, data.min_elevation_deg, f"threshold {data.min_elevation_deg:g}°")
    if not data.passes:
        ax.text(
            0.5,
            0.55,
            f"No passes above {data.min_elevation_deg:g}° in these {data.days:g} days.",
            transform=ax.transAxes,
            ha="center",
            fontsize=9,
            color=style.INK_SECONDARY,
        )
        return fig
    t = marks.times([p.culmination for p in data.passes])
    elevation = np.asarray([p.max_elevation_deg for p in data.passes], dtype=np.float64)
    ax.vlines(
        t,
        data.min_elevation_deg,
        elevation,
        color=style.SERIES[0],
        linewidth=style.LINE_PT,
        zorder=3,
    )
    marks.dots(ax, t, elevation)
    k = int(np.argmax(elevation))
    best = data.passes[k]
    ax.annotate(
        f"highest {best.max_elevation_deg:.0f}°, {best.culmination.astimezone(UTC):%d %b %H:%M}",
        (t[k], float(elevation[k])),
        xytext=(0, 8),
        textcoords="offset points",
        ha="center",
        va="bottom",
        fontsize=7.5,
        color=style.INK,
        annotation_clip=False,
    )
    return fig


def _signed(value: float, decimals: int) -> str:
    text = f"{value:+.{decimals}f}"
    return text.replace("-", "−") if float(text) != 0 else f"{0:.{decimals}f}"


def drift(data: DriftResponse, source: str) -> Figure:
    """J2's rates against inclination at this orbit's size and shape, this orbit marked."""
    curves = data.curves
    me = data.mean_elements
    i = me.inclination_deg
    fig, ax = page(
        Page(
            title="How J2 turns the orbit, by inclination",
            subtitle=(
                f"First-order J2 at {data.element_set.object_name}'s mean size and shape "
                f"(a = {marks.number(me.semi_major_axis_km)} km, e = {me.eccentricity:.4f}); "
                f"at its inclination, {i:.2f}°, the node turns "
                f"{_signed(data.j2.raan_deg_per_day, 3)} °/day and the perigee "
                f"{_signed(data.j2.arg_perigee_deg_per_day, 3)} °/day"
            ),
            source=source,
            x_title="inclination, °",
            y_title="rate, °/day",
        ),
        right_in=0.75,
    )
    x = np.asarray(curves.inclination_deg, dtype=np.float64)
    node = np.asarray(curves.raan_deg_per_day, dtype=np.float64)
    perigee = np.asarray(curves.arg_perigee_deg_per_day, dtype=np.float64)
    sun = data.sun.sun_deg_per_day
    lo = float(min(node.min(), perigee.min(), 0.0))
    sso = data.sun.sun_synchronous_inclination_deg is not None
    hi = float(max(node.max(), perigee.max(), sun if sso else 0.0))
    span = hi - lo or 1.0
    ax.set_xlim(0, 180)
    ax.set_ylim(lo - 0.08 * span, hi + 0.12 * span)
    ax.xaxis.set_major_locator(FixedLocator([0.0, 30.0, 60.0, 90.0, 120.0, 150.0, 180.0]))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _pos: f"{v:.0f}°"))
    # High orbits turn by hundredths of a degree a day: as many decimals as the ticks need.
    ticks = ax.get_yticks()
    places = marks.decimals(float(ticks[1] - ticks[0]))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _pos: _signed(v, places) if v else "0"))
    ax.axhline(0, color=style.AXIS, linewidth=0.72, zorder=2)
    if sso:
        marks.reference_y(ax, sun, f"sun-synchronous, {_signed(sun, 4)} °/day")
    marks.reference_x(ax, i, f"this orbit, {i:.2f}°", ha="left" if i < 120 else "right")
    ax.plot(x, node, color=style.SERIES[0], zorder=3)
    ax.plot(x, perigee, color=style.SERIES[1], zorder=3)
    marks.dots(ax, [i], [data.j2.raan_deg_per_day], color=style.SERIES[0], zorder=5)
    marks.dots(ax, [i], [data.j2.arg_perigee_deg_per_day], color=style.SERIES[1], zorder=5)
    # Slot 2 is under 3:1 on white: both lines are named at their ends.
    apart = abs(node[-1] - perigee[-1]) / span < 0.06
    marks.end_label(ax, 180, float(node[-1]), "node", dy_pt=-5 if apart else 0)
    marks.end_label(ax, 180, float(perigee[-1]), "perigee", dy_pt=5 if apart else 0)
    return fig


def _runs(points: Sequence[LambertPoint]) -> list[tuple[bool, list[LambertPoint]]]:
    """Consecutive arcs with the same safety, sharing their boundary point."""
    runs: list[tuple[bool, list[LambertPoint]]] = []
    for p in points:
        if runs and runs[-1][0] == p.safe:
            runs[-1][1].append(p)
        else:
            runs.append((p.safe, [runs[-1][1][-1], p] if runs else [p]))
    return runs


def _duration(seconds: float) -> str:
    """Flight times as the app writes them: "40 min", "1.9 h", "2.5 d"."""
    hours = seconds / 3_600
    if hours < 1:
        return f"{float(f'{seconds / 60:.2g}'):g} min"
    if hours < 24:
        return f"{float(f'{hours:.2g}'):g} h"
    return f"{float(f'{hours / 24:.2g}'):g} d"


def _delta_v(m_s: float) -> str:
    return f"{marks.number(m_s, 1)} m/s"


def transfer(data: LambertResponse, source: str) -> Figure:
    """Both burns' Δv against flight time; arcs into the atmosphere dashed, the least marked."""
    fig, ax = page(
        Page(
            title="Δv against flight time",
            subtitle=(
                f"From {data.from_element_set.object_name} to {data.to_element_set.object_name},"
                f" leaving {when(data.depart)}: both burns, by Lambert's problem (two-body). "
                "Dashed: arcs that dip below 100 km"
            ),
            source=source,
            x_title="flight time, hours",
            y_title="Δv, m/s (log scale)",
        ),
    )
    ax.set_yscale("log")
    ax.yaxis.set_minor_locator(NullLocator())
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _pos: marks.number(v)))
    if not data.points:
        ax.text(
            0.5,
            0.55,
            "No arc for any flight time in this window.",
            transform=ax.transAxes,
            ha="center",
            fontsize=9,
            color=style.INK_SECONDARY,
        )
        return fig
    hours = np.asarray([p.tof_s / 3_600 for p in data.points], dtype=np.float64)
    dv = np.asarray([p.delta_v_ms for p in data.points], dtype=np.float64)
    ax.set_xlim(float(hours.min()), float(hours.max()))
    lo, hi = float(dv.min()) / 1.25, float(dv.max()) * 1.25
    ax.set_ylim(lo, hi)
    ax.yaxis.set_major_locator(FixedLocator(marks.log_ticks(lo, hi)))
    for safe, run in _runs(data.points):
        ax.plot(
            [p.tof_s / 3_600 for p in run],
            [p.delta_v_ms for p in run],
            color=style.SERIES[0] if safe else style.INK_SECONDARY,
            linewidth=style.LINE_PT if safe else style.REFERENCE_PT,
            linestyle="-" if safe else style.REFERENCE_DASH,
            zorder=3,
        )
    if data.best is not None:
        b = data.best
        marks.dots(ax, [b.tof_s / 3_600], [b.delta_v_ms])
        ax.annotate(
            f"least Δv {_delta_v(b.delta_v_ms)}, arriving after {_duration(b.tof_s)}",
            (b.tof_s / 3_600, b.delta_v_ms),
            xytext=(0, -10),
            textcoords="offset points",
            ha="center",
            va="top",
            fontsize=7.5,
            color=style.INK,
        )
    return fig
