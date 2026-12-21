"""Marks drawn the app's way: bars with a rounded data end and square baseline, 2 px gaps,
dots ringed in the page color, dashed reference lines that end in their name.

Sizes are in points, so a PNG drawn at 200 dpi looks like the SVG.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any, Final

import matplotlib.dates as mdates
import numpy as np
from matplotlib.axes import Axes
from matplotlib.backend_bases import RendererBase
from matplotlib.patches import Patch
from matplotlib.path import Path
from matplotlib.transforms import IdentityTransform, Transform

from orbital.figures import style


def bar_path(
    baseline: float,
    end: float,
    side0: float,
    side1: float,
    radius: float,
    horizontal: bool,
) -> Path:
    """A bar in display units from ``baseline`` to ``end``, between ``side0`` and ``side1``,
    its data-end corners rounded by up to ``radius``."""
    c0, c1 = min(side0, side1), max(side0, side1)
    if c1 - c0 < 1.0:  # too thin to show after the gap: one pixel
        c1 = c0 + 1.0
    sign = 1.0 if end >= baseline else -1.0
    k = max(0.0, min(radius, (c1 - c0) / 2, abs(end - baseline)))
    across_along = [
        (c0, baseline),
        (c0, end - sign * k),
        (c0, end),
        (c0 + k, end),
        (c1 - k, end),
        (c1, end),
        (c1, end - sign * k),
        (c1, baseline),
        (c0, baseline),
    ]
    codes = [
        Path.MOVETO,
        Path.LINETO,
        Path.CURVE3,
        Path.CURVE3,
        Path.LINETO,
        Path.CURVE3,
        Path.CURVE3,
        Path.LINETO,
        Path.CLOSEPOLY,
    ]
    vertices = [(a, c) for c, a in across_along] if horizontal else across_along
    return Path(np.asarray(vertices, dtype=np.float64), codes)


def _pixels(renderer: RendererBase, points: float) -> float:
    """Points in the renderer's display units (pixels for PNG, points for SVG)."""
    return float(np.asarray(renderer.points_to_pixels(points)))


class RoundedBar(Patch):
    """A bar given in data coordinates, rounded and gapped in display space at draw time,
    so the corners stay round on any scale (linear or log) and at any dpi."""

    def __init__(
        self,
        baseline: float,
        end: float,
        side0: float,
        side1: float,
        *,
        horizontal: bool = False,
        gap: bool = False,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self._data = (baseline, end, side0, side1)
        self._horizontal = horizontal
        self._gap = gap
        self._path = Path(np.zeros((1, 2)))

    def get_path(self) -> Path:
        return self._path

    def get_transform(self) -> Transform:
        return IdentityTransform()

    def draw(self, renderer: RendererBase) -> None:
        if self.axes is None:
            return
        baseline, end, side0, side1 = self._data
        if self._horizontal:
            points = [(baseline, side0), (end, side1)]
        else:
            points = [(side0, baseline), (side1, end)]
        (x0, y0), (x1, y1) = self.axes.transData.transform(points)
        half_gap = _pixels(renderer, style.GAP_PT) / 2 if self._gap else 0.0
        radius = _pixels(renderer, style.RADIUS_PT)
        if self._horizontal:
            lo, hi = min(y0, y1) + half_gap, max(y0, y1) - half_gap
            self._path = bar_path(x0, x1, lo, hi, radius, horizontal=True)
        else:
            lo, hi = min(x0, x1) + half_gap, max(x0, x1) - half_gap
            self._path = bar_path(y0, y1, lo, hi, radius, horizontal=False)
        super().draw(renderer)


def bars(
    ax: Axes,
    edges: Sequence[float],
    counts: Sequence[float],
    *,
    baseline: float = 0.0,
    color: str = style.SERIES[0],
) -> None:
    """A histogram's bars: bin k spans edges[k] to edges[k + 1], touching bars 2 px apart."""
    for k, n in enumerate(counts):
        if n <= 0:
            continue
        ax.add_patch(
            RoundedBar(baseline, n, edges[k], edges[k + 1], gap=True, facecolor=color, linewidth=0)
        )


def dots(
    ax: Axes,
    x: Sequence[float] | np.ndarray,
    y: Sequence[float] | np.ndarray,
    *,
    color: str = style.SERIES[0],
    filled: bool = True,
    zorder: float = 4,
) -> None:
    """8 px dots with a 2 px ring in the page color, so they read where they cross a line."""
    ax.plot(
        x,
        y,
        linestyle="none",
        marker="o",
        markersize=style.DOT_PT + 2 * style.RING_PT,
        markerfacecolor=color if filled else style.SURFACE,
        markeredgecolor=style.SURFACE if filled else color,
        markeredgewidth=style.RING_PT,
        zorder=zorder,
        clip_on=False,
    )


def reference_y(ax: Axes, y: float, label: str, *, side: str = "right") -> None:
    """A horizontal reference line across the plot, ending in its name and number."""
    ax.axhline(
        y,
        color=style.INK_SECONDARY,
        linewidth=style.REFERENCE_PT,
        linestyle=style.REFERENCE_DASH,
        zorder=2,
    )
    x = 1.0 if side == "right" else 0.0
    ax.annotate(
        label,
        (x, y),
        xycoords=("axes fraction", "data"),
        xytext=(-2 if side == "right" else 2, 3),
        textcoords="offset points",
        ha=side,
        va="bottom",
        fontsize=7.5,
        color=style.INK_SECONDARY,
    )


def reference_x(ax: Axes, x: float, label: str, *, ha: str = "left") -> None:
    """A vertical reference line through the plot, its name at the top."""
    ax.axvline(
        x,
        color=style.INK_SECONDARY,
        linewidth=style.REFERENCE_PT,
        linestyle=style.REFERENCE_DASH,
        zorder=2,
    )
    ax.annotate(
        label,
        (x, 1.0),
        xycoords=("data", "axes fraction"),
        xytext=(3 if ha == "left" else -3, -3),
        textcoords="offset points",
        ha=ha,
        va="top",
        fontsize=7.5,
        color=style.INK_SECONDARY,
    )


def end_label(ax: Axes, x: float, y: float, text: str, *, dy_pt: float = 0.0) -> None:
    """A direct label at a line's end, in the text ink (never the series color)."""
    ax.annotate(
        text,
        (x, y),
        xytext=(5, dy_pt),
        textcoords="offset points",
        ha="left",
        va="center",
        fontsize=8,
        color=style.INK,
        annotation_clip=False,
    )


def utc_axis(ax: Axes, span_days: float) -> None:
    """Dates and times on the x axis, in UTC, concise: a window within a day writes its date
    once beside the axis; a longer one writes each day at its tick."""
    locator = mdates.AutoDateLocator(tz=UTC, minticks=4, maxticks=8)  # type: ignore[no-untyped-call]
    day = "%b %Y, UTC" if span_days > 1 else "%d %b %Y, UTC"
    ax.xaxis.set_major_locator(locator)
    ax.xaxis.set_major_formatter(
        mdates.ConciseDateFormatter(  # type: ignore[no-untyped-call]
            locator,
            tz=UTC,
            formats=["%Y", "%b", "%d %b", "%H:%M", "%H:%M", "%S.%f"],
            offset_formats=["UTC", "%Y, UTC", "%b %Y, UTC", day, day, day],
        )
    )


def times(values: Sequence[datetime]) -> np.ndarray:
    """Datetimes as Matplotlib's date numbers (UTC)."""
    numbers = mdates.date2num([v.astimezone(UTC) for v in values])  # type: ignore[no-untyped-call]
    return np.asarray(numbers, dtype=np.float64)


def number(value: float, decimals: int = 0) -> str:
    """1234.5 -> "1,235"; true minus signs."""
    return f"{value:,.{decimals}f}".replace("-", "−")


def decimals(step: float) -> int:
    """How many decimals tell ticks ``step`` apart from each other, exactly."""
    return next((d for d in range(8) if abs(round(step, d) - step) < step * 1e-6), 8)


def log_ticks(lo: float, hi: float) -> list[float]:
    """Ticks at 1, 2 and 5 x 10^k inside [lo, hi]; a range too narrow for three of them gets
    round linear steps instead (as the app's charts)."""
    ticks = [
        m * 10.0**k
        for k in range(int(np.floor(np.log10(lo))), int(np.ceil(np.log10(hi))) + 1)
        for m in (1, 2, 5)
        if lo * (1 - 1e-9) <= m * 10.0**k <= hi * (1 + 1e-9)
    ]
    if len(ticks) >= 3:
        return ticks
    rough = (hi - lo) / 4
    magnitude = 10 ** np.floor(np.log10(rough))
    step = next(m * magnitude for m in (1, 2, 5, 10) if m * magnitude >= rough)
    first = np.ceil(lo / step) * step
    return [float(v) for v in np.arange(first, hi + step * 1e-9, step)]


#: Labels on a map or over lines sit on the page color, so a line under them does not cut them.
LABEL_BOX: Final = {"boxstyle": "round,pad=0.2", "facecolor": style.SURFACE, "edgecolor": "none"}
