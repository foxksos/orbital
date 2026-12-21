"""Natural Earth's 1:110m land (public domain), bundled for maps drawn offline.

``data/ne_110m_land.json`` records the file's source, retrieval date and
checksum. Each polygon is its outer ring followed by its holes.
"""

from __future__ import annotations

import json
from functools import cache
from importlib.resources import files
from typing import Final

import numpy as np
from matplotlib.path import Path

SOURCE: Final = "Land: Natural Earth (public domain)."


@cache
def land_path() -> Path:
    """Every land polygon as one compound path, holes wound against their outer ring."""
    data = json.loads(files("orbital.figures").joinpath("data/ne_110m_land.json").read_text())
    vertices: list[np.ndarray] = []
    codes: list[np.ndarray] = []
    for polygon in data["polygons"]:
        for k, ring in enumerate(polygon):
            points = np.asarray(ring, dtype=np.float64)
            # Shoelace sign: outer rings counter-clockwise, holes clockwise (non-zero filling).
            area = float(np.sum(points[:-1, 0] * points[1:, 1] - points[1:, 0] * points[:-1, 1]))
            if (area < 0) == (k == 0):
                points = points[::-1]
            ring_codes = np.full(len(points), Path.LINETO, dtype=Path.code_type)
            ring_codes[0] = Path.MOVETO
            ring_codes[-1] = Path.CLOSEPOLY
            vertices.append(points)
            codes.append(ring_codes)
    return Path(np.concatenate(vertices), np.concatenate(codes))
