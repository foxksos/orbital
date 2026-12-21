"""A figure's page: title, subtitle, the plot, axis titles and a source line; and its file.

Every figure says what it shows and where its numbers come from, because a
figure travels without the app around it (into a report, a slide, a paper).
The layout is fixed in inches, so the same inputs always give the same file.
"""

from __future__ import annotations

import io
import textwrap
from dataclasses import dataclass
from typing import Final, Literal

from matplotlib.axes import Axes
from matplotlib.figure import Figure

from orbital.figures import style

Format = Literal["svg", "png"]
MEDIA_TYPES: Final[dict[str, str]] = {"svg": "image/svg+xml", "png": "image/png"}

# Line heights in inches for the type sizes used on the page.
_TITLE_PT: Final = 11.0
_SUBTITLE_PT: Final = 8.5
_SOURCE_PT: Final = 7.0
_LINE: Final = 1.3 / 72  # inches per point of type, with leading


@dataclass(frozen=True)
class Page:
    """What a figure says about itself."""

    title: str
    subtitle: str | None
    source: str
    x_title: str | None = None
    #: Written above the plot's top-left corner, horizontally, as the app's charts do.
    y_title: str | None = None


def _wrap(text: str | None, points: float, width_in: float) -> list[str]:
    if not text:
        return []
    # About 0.55 em per character in DejaVu Sans.
    chars = max(20, int(width_in * 72 / (points * 0.55)))
    return textwrap.wrap(text, chars, break_on_hyphens=False)


def page(
    p: Page,
    *,
    width_in: float = style.WIDTH_IN,
    plot_height_in: float = 2.6,
    left_in: float = 0.7,
    right_in: float = 0.3,
    x_ticks: bool = True,
) -> tuple[Figure, Axes]:
    """A figure with one plot, its words placed around it."""
    fig, axes = panels(
        p,
        [p.y_title],
        width_in=width_in,
        plot_height_in=plot_height_in,
        left_in=left_in,
        right_in=right_in,
        x_ticks=x_ticks,
    )
    return fig, axes[0]


def panels(
    p: Page,
    y_titles: list[str | None],
    *,
    width_in: float = style.WIDTH_IN,
    plot_height_in: float = 2.6,
    left_in: float = 0.7,
    right_in: float = 0.3,
    x_ticks: bool = True,
) -> tuple[Figure, list[Axes]]:
    """A figure with plots stacked on one time or distance axis (small multiples), each with
    its own y axis and title; the x axis is labeled once, under the last."""
    text_width = width_in - 0.3
    title = _wrap(p.title, _TITLE_PT, text_width)
    subtitle = _wrap(p.subtitle, _SUBTITLE_PT, text_width)
    source = _wrap(p.source, _SOURCE_PT, text_width)
    row_gap = 0.34  # room for the next panel's title

    top_in = (
        0.16
        + len(title) * _TITLE_PT * _LINE
        + len(subtitle) * _SUBTITLE_PT * _LINE
        + (0.34 if y_titles[0] else 0.16)
    )
    bottom_in = (
        (0.3 if x_ticks else 0.05)
        + (0.2 if p.x_title else 0.0)
        + 0.12
        + len(source) * _SOURCE_PT * _LINE
        + 0.1
    )
    rows = len(y_titles)
    plots_in = rows * plot_height_in + (rows - 1) * row_gap
    height_in = top_in + plots_in + bottom_in

    def at(y_in: float) -> float:
        return 1.0 - y_in / height_in

    fig = Figure(figsize=(width_in, height_in))
    axes: list[Axes] = []
    for k, y_title in enumerate(y_titles):
        top = top_in + k * (plot_height_in + row_gap)
        ax = fig.add_axes(
            (
                left_in / width_in,
                at(top + plot_height_in),
                (width_in - left_in - right_in) / width_in,
                plot_height_in / height_in,
            ),
            sharex=axes[0] if axes else None,
        )
        if k < rows - 1:
            ax.tick_params(labelbottom=False)
        if y_title:
            fig.text(
                left_in / width_in,
                at(top - 0.08),
                y_title,
                fontsize=8,
                color=style.INK_SECONDARY,
                va="bottom",
            )
        axes.append(ax)

    x0 = 0.15 / width_in
    y = 0.16
    for line in title:
        fig.text(x0, at(y), line, fontsize=_TITLE_PT, fontweight="bold", color=style.INK, va="top")
        y += _TITLE_PT * _LINE
    for line in subtitle:
        fig.text(x0, at(y), line, fontsize=_SUBTITLE_PT, color=style.INK_SECONDARY, va="top")
        y += _SUBTITLE_PT * _LINE
    if p.x_title:
        axes[-1].set_xlabel(p.x_title, loc="right", labelpad=4)
    y = height_in - 0.1 - len(source) * _SOURCE_PT * _LINE
    for line in source:
        fig.text(x0, at(y), line, fontsize=_SOURCE_PT, color=style.INK_SECONDARY, va="top")
        y += _SOURCE_PT * _LINE
    return fig, axes


def render(fig: Figure, fmt: Format) -> bytes:
    """The figure's file: the same bytes for the same figure (no dates, fixed SVG ids)."""
    buffer = io.BytesIO()
    if fmt == "svg":
        fig.savefig(buffer, format="svg", metadata={"Date": None})
    elif fmt == "png":
        fig.savefig(buffer, format="png", dpi=style.PNG_DPI, metadata={"Software": None})
    else:  # pragma: no cover - the API validates the format
        raise ValueError(f"no such format: {fmt}")
    return buffer.getvalue()


def filename(stem: str, fmt: Format) -> str:
    """A file name for a download: letters, digits and dashes only."""
    safe = "".join(c if c.isalnum() else "-" for c in stem.lower()).strip("-")
    while "--" in safe:
        safe = safe.replace("--", "-")
    return f"orbital-{safe or 'figure'}.{fmt}"
