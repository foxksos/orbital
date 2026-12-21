"""The ISS check as a figure: SGP4 minus NASA's ephemeris over time, in the station's own
directions (radial, in-track, cross-track)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, MaxNLocator

from orbital.figures import marks, style
from orbital.figures.canvas import Page, panels

if TYPE_CHECKING:
    from orbital.analysis.validation import Comparison


def iss_check(comparison: Comparison, source: str) -> Figure:
    """One panel per direction, each on its own scale: the in-track difference grows a hundred
    times larger than the others, which on one axis would flatten them into a line."""
    age = np.asarray(comparison.age_days, dtype=np.float64)
    order = np.argsort(age, kind="stable")
    age = age[order]
    parts = (
        ("in-track", np.asarray(comparison.in_track_km, dtype=np.float64)[order]),
        ("radial", np.asarray(comparison.radial_km, dtype=np.float64)[order]),
        ("cross-track", np.asarray(comparison.cross_track_km, dtype=np.float64)[order]),
    )
    distance = np.asarray(comparison.distance_km, dtype=np.float64)
    rms = float(np.sqrt(np.mean(distance**2))) if age.size else 0.0
    fig, axes = panels(
        Page(
            title="SGP4 against NASA's ISS ephemeris",
            subtitle=(
                "SGP4 minus NASA's predicted ephemeris in the station's own directions, by the "
                f"element set's age: {age.size:,} times, {rms:.2f} km RMS distance. Each "
                "panel has its own scale"
            ),
            source=source,
            x_title="days from the element set's epoch",
        ),
        [f"{name}, km" for name, _ in parts],
        plot_height_in=1.15,
    )
    for ax, (_name, values) in zip(axes, parts, strict=True):
        ax.axhline(0, color=style.AXIS, linewidth=0.72, zorder=2)
        ax.yaxis.set_major_locator(MaxNLocator(nbins=3))
        ax.yaxis.set_major_formatter(
            FuncFormatter(lambda v, _pos: marks.number(v, 0 if v % 1 == 0 else 1))
        )
        if age.size:
            ax.plot(age, values, color=style.SERIES[0], linewidth=1.0, zorder=3)
    if age.size:
        axes[0].set_xlim(float(age[0]), float(age[-1]))
    return fig
