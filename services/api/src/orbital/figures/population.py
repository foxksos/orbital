"""Figures of a catalog snapshot's population, drawn from the API's own results:
the regimes, the inclination and mean-altitude histograms, and the scatter of
inclination against mean altitude."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Final, Literal

import numpy as np
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle
from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator

from orbital.figures import marks, style
from orbital.figures.canvas import Page, page

if TYPE_CHECKING:
    from orbital.api.catalog import Cell, HistogramOut, ScatterResponse, StatisticsResponse

Scope = Literal["low", "all"]

LOG_ALTITUDE_TICKS: Final = (100.0, 1_000.0, 10_000.0, 100_000.0, 1_000_000.0)
LOW_ALTITUDE_TICKS: Final = (100.0, 500.0, 1_000.0, 1_500.0, 2_000.0)
INCLINATION_TICKS: Final = (0.0, 30.0, 60.0, 90.0, 120.0, 150.0, 180.0)


def compact(value: float, compact_axis: bool) -> str:
    """Axis numbers: in full under 10,000, compact above (one style per axis), as the app."""
    if not compact_axis:
        return marks.number(value)
    if abs(value) >= 1e6:
        return f"{value / 1e6:.3g}M"
    if abs(value) >= 1e3:
        return f"{value / 1e3:.3g}K"
    return marks.number(value)


def _count_axis(ticks: Sequence[float]) -> FuncFormatter:
    big = any(abs(t) >= 10_000 for t in ticks)
    return FuncFormatter(lambda v, _pos: compact(v, big))


def nice_ticks(top: float, target: int = 4) -> list[float]:
    """Round ticks (1, 2 or 5 x 10^k steps) from 0 to at least ``top``, for counts: whole."""
    if top <= 0:
        return [0.0, 1.0]
    rough = top / target
    magnitude = 10 ** np.floor(np.log10(rough))
    step = max(1.0, next(m * magnitude for m in (1, 2, 5, 10) if m * magnitude >= rough))
    count = int(np.ceil(top / step - 1e-9))
    return [float(round(k * step, 10)) for k in range(count + 1)]


def regimes(stats: StatisticsResponse, source: str) -> Figure:
    """Objects per orbital regime: one bar each, its count at its end."""
    rows = stats.regimes
    fig, ax = page(
        Page(
            title="Orbital regimes",
            subtitle=f"{marks.number(stats.total)} objects, from each element set's mean orbit",
            source=source,
        ),
        plot_height_in=0.34 * len(rows),
        left_in=0.85,
        right_in=0.9,
        x_ticks=False,
    )
    top = max([1, *[r.count for r in rows]])
    ax.set_xlim(0, top)
    ax.set_ylim(len(rows) - 0.5, -0.5)
    ax.grid(False)
    ax.spines["bottom"].set_visible(False)
    ax.spines["left"].set_visible(True)
    ax.xaxis.set_major_locator(NullLocator())
    ax.yaxis.set_major_locator(FixedLocator(range(len(rows))))
    ax.set_yticklabels([r.regime for r in rows])
    half = 16 / 28 / 2  # a 16 px bar in a 28 px row, as on screen
    for k, r in enumerate(rows):
        if r.count > 0:
            ax.add_patch(
                marks.RoundedBar(
                    0,
                    r.count,
                    k - half,
                    k + half,
                    horizontal=True,
                    facecolor=style.SERIES[0],
                    linewidth=0,
                )
            )
        ax.annotate(
            marks.number(r.count),
            (r.count, k),
            xytext=(5, 0),
            textcoords="offset points",
            va="center",
            fontsize=8,
            color=style.INK,
            annotation_clip=False,
        )
    return fig


def _histogram(
    h: HistogramOut,
    *,
    title: str,
    subtitle: str,
    source: str,
    x_title: str,
    x_ticks: Sequence[float],
    x_label: FuncFormatter,
    log: bool,
) -> Figure:
    y_title = "objects" + (" (log scale)" if log else "")
    fig, ax = page(
        Page(title=title, subtitle=subtitle, source=source, x_title=x_title, y_title=y_title)
    )
    counts = list(h.counts)
    top = max([1, *counts])
    if log:
        ax.set_xscale("log")
        ax.set_yscale("log")
        y_ticks = [10.0**k for k in range(int(np.floor(np.log10(top))) + 1)]
        floor = 0.5  # a bin of one object still shows
        ax.set_ylim(floor, top * 1.6)
    else:
        y_ticks = nice_ticks(top)
        floor = 0.0
        ax.set_ylim(0, max(top, y_ticks[-1]))
    ax.set_xlim(h.edges[0], h.edges[-1])
    ax.xaxis.set_major_locator(FixedLocator(list(x_ticks)))
    ax.xaxis.set_minor_locator(NullLocator())
    ax.xaxis.set_major_formatter(x_label)
    ax.yaxis.set_major_locator(FixedLocator(y_ticks))
    ax.yaxis.set_minor_locator(NullLocator())
    ax.yaxis.set_major_formatter(_count_axis(y_ticks))
    marks.bars(ax, h.edges, counts, baseline=floor)
    return fig


def inclination(stats: StatisticsResponse, source: str) -> Figure:
    return _histogram(
        stats.inclination,
        title="Inclination",
        subtitle="2° bins: 0° equatorial and prograde, 90° polar, beyond 90° retrograde",
        source=source,
        x_title="inclination, °",
        x_ticks=INCLINATION_TICKS,
        x_label=FuncFormatter(lambda v, _pos: f"{v:.0f}°"),
        log=False,
    )


def altitude(stats: StatisticsResponse, scope: Scope, source: str) -> Figure:
    if scope == "low":
        h = stats.altitude_low
        outside = h.below + h.above + h.unknown
        subtitle = "Low orbits in 25-km bins" + (
            f"; {marks.number(outside)} objects outside 100–2,000 km are not shown"
            if outside
            else ""
        )
        ticks: Sequence[float] = LOW_ALTITUDE_TICKS
        label = FuncFormatter(lambda v, _pos: marks.number(v))
    else:
        h = stats.altitude
        subtitle = (
            "Every orbit, both axes on log scales (ten bins per decade): low orbits, "
            "navigation constellations, the geostationary ring"
        )
        ticks = LOG_ALTITUDE_TICKS
        label = FuncFormatter(lambda v, _pos: compact(v, True))
    return _histogram(
        h,
        title="Mean altitude",
        subtitle=subtitle,
        source=source,
        x_title="mean altitude, km",
        x_ticks=ticks,
        x_label=label,
        log=scope == "all",
    )


def _cell_text(cell: Cell) -> str:
    return (
        f"{marks.number(cell.count)} objects at {marks.number(cell.altitude_min_km)}–"
        f"{marks.number(cell.altitude_max_km)} km, {cell.inclination_min_deg:.0f}–"
        f"{cell.inclination_max_deg:.0f}°"
    )


def scatter(points: ScatterResponse, scope: Scope, source: str) -> Figure:
    """Each object a dot: inclination across, mean altitude up; the densest cell named."""
    x = np.asarray(points.inclination_deg, dtype=np.float64)
    y = np.asarray(points.mean_altitude_km, dtype=np.float64)
    lo, hi = (100.0, 2_000.0) if scope == "low" else (100.0, 1_000_000.0)
    inside = (y >= lo) & (y <= hi)
    outside = int(np.count_nonzero(~inside)) + points.unknown
    shown = int(np.count_nonzero(inside))
    reach = "low orbits, 100–2,000 km" if scope == "low" else "every orbit, altitude on a log scale"
    rest = (
        f"; {marks.number(outside)} outside this range or without a mean orbit" if outside else ""
    )
    cells = points.densest_low if scope == "low" else points.densest_all
    crowded = f". Most crowded (outlined): {_cell_text(cells[0])}" if cells else ""
    subtitle = f"{marks.number(shown)} objects, each a dot; {reach}{rest}{crowded}."
    fig, ax = page(
        Page(
            title="Inclination and mean altitude",
            subtitle=subtitle,
            source=source,
            x_title="inclination, °",
            y_title="mean altitude, km" + ("" if scope == "low" else " (log scale)"),
        ),
        plot_height_in=3.0,
    )
    ax.grid(True, axis="both")
    ax.set_xlim(0, 180)
    ax.xaxis.set_major_locator(FixedLocator(list(INCLINATION_TICKS)))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _pos: f"{v:.0f}°"))
    if scope == "all":
        ax.set_yscale("log")
        ax.yaxis.set_major_locator(FixedLocator(list(LOG_ALTITUDE_TICKS)))
        ax.yaxis.set_minor_locator(NullLocator())
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _pos: compact(v, True)))
    else:
        ax.yaxis.set_major_locator(FixedLocator(list(LOW_ALTITUDE_TICKS)))
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _pos: marks.number(v)))
    ax.set_ylim(lo, hi)
    # Small translucent dots show where objects crowd; the layer is an image inside the SVG.
    ax.scatter(
        x[inside],
        y[inside],
        s=7.0,
        color=style.SERIES[0],
        alpha=0.45,
        linewidths=0,
        rasterized=True,
        zorder=3,
    )
    if cells:
        # The most crowded cell is outlined; the subtitle says what it holds.
        cell = cells[0]
        ax.add_patch(
            Rectangle(
                (cell.inclination_min_deg, cell.altitude_min_km),
                cell.inclination_max_deg - cell.inclination_min_deg,
                cell.altitude_max_km - cell.altitude_min_km,
                fill=False,
                edgecolor=style.INK,
                linewidth=0.9,
                zorder=5,
            )
        )
    return fig
