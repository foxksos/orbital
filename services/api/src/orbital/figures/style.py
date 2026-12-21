"""The look of ORBITAL's report figures (ADR 0012).

The validated palette's light steps on a white page: the same hues as the
app's charts, stepped for print and for reports read on white. The colors
are checked against ``packages/golden/palette.json``, which the web app's
tokens are checked against too.

Slots 2 and 3 are under 3:1 contrast on white, so a figure that uses them
labels those marks directly. Text never wears a series color.
"""

from __future__ import annotations

from typing import Any, Final, cast

import matplotlib
from cycler import cycler

#: Categorical slots 1-3, light steps (blue, orange, aqua), in this fixed order.
SERIES: Final = ("#257de0", "#f47230", "#00b894")

SURFACE: Final = "#ffffff"
INK: Final = "#191919"
INK_SECONDARY: Final = "#666666"
GRIDLINE: Final = "#e7e7e7"
AXIS: Final = "#c2c2c2"
#: Land on a map: a backdrop a step off the page, so the data stays the loudest thing.
LAND: Final = "#ececec"

#: Bundled with Matplotlib, so figures look the same on every machine, offline.
FONT: Final = "DejaVu Sans"

#: 720 x 400 at 100 dpi; PNGs are drawn at twice that.
WIDTH_IN: Final = 7.2
HEIGHT_IN: Final = 4.0
PNG_DPI: Final = 200

#: Mark sizes in points (1 px at 100 dpi = 0.72 pt): 2 px lines, 4 px rounded data ends,
#: 2 px gaps between touching bars, 8 px dots with a 2 px ring in the page color.
LINE_PT: Final = 1.44
RADIUS_PT: Final = 2.88
GAP_PT: Final = 1.44
DOT_PT: Final = 5.76
RING_PT: Final = 1.44
#: Reference lines: 1.5 px, dashed about 6 on and 4 off.
REFERENCE_PT: Final = 1.08
REFERENCE_DASH: Final = (0, (4.0, 2.7))

RC: Final[dict[str, Any]] = {
    "font.family": FONT,
    "font.size": 8.5,
    "text.color": INK,
    "axes.facecolor": SURFACE,
    "axes.edgecolor": AXIS,
    "axes.linewidth": 0.72,
    "axes.labelcolor": INK_SECONDARY,
    "axes.labelsize": 8,
    "axes.prop_cycle": cycler(color=list(SERIES)),
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.spines.left": False,
    "axes.grid": True,
    "axes.grid.axis": "y",
    "axes.axisbelow": True,
    "grid.color": GRIDLINE,
    "grid.linewidth": 0.72,
    "xtick.color": AXIS,
    "ytick.color": AXIS,
    "xtick.labelcolor": INK_SECONDARY,
    "ytick.labelcolor": INK_SECONDARY,
    "xtick.labelsize": 8,
    "ytick.labelsize": 8,
    "xtick.major.size": 0,
    "ytick.major.size": 0,
    "xtick.minor.size": 0,
    "ytick.minor.size": 0,
    "xtick.major.pad": 5,
    "ytick.major.pad": 5,
    "lines.linewidth": LINE_PT,
    "lines.solid_capstyle": "round",
    "lines.solid_joinstyle": "round",
    "lines.dash_capstyle": "butt",
    "legend.frameon": False,
    "legend.fontsize": 8,
    "figure.facecolor": SURFACE,
    "figure.dpi": 100,
    "savefig.facecolor": SURFACE,
    # Deterministic SVG: fixed ids, glyphs as paths (no font lookup by the viewer).
    "svg.hashsalt": "orbital",
    "svg.fonttype": "path",
    # Text is text: a "$" in a search or a name is not the start of a formula.
    "text.parse_math": False,
    "path.simplify": True,
}


def apply() -> None:
    """Set ORBITAL's figure style for this process (only ORBITAL draws with Matplotlib here)."""
    cast(Any, matplotlib.rcParams).update(RC)
