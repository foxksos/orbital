"""Population statistics of a catalog snapshot: how many objects, how high, how inclined,
and each object's place on the altitude-inclination plane.

The counts come from the same rows as the catalog table, with the same
filters, so every histogram adds up to the table's total: an object whose
value falls outside the bins is counted apart (below, above or unknown),
never dropped.

Altitude is the *mean* altitude, (perigee + apogee) / 2: the semi-major axis
less the WGS-72 equatorial radius, from SGP4's Brouwer mean elements (as the
table's perigee and apogee). For an eccentric orbit it is not where the
object spends its time; filter by regime to set those apart.
"""

from __future__ import annotations

import statistics as stats
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from orbital.catalog.gp import REGIMES
from orbital.catalog.store import Catalog, Filters

#: Low orbits in detail: 100 to 2,000 km in 25-km bins.
ALTITUDE_LOW_EDGES: Final = tuple(float(e) for e in range(100, 2_001, 25))
#: All orbits: 100 km to 1,000,000 km, ten bins per decade.
ALTITUDE_LOG_EDGES: Final = tuple(float(round(10 ** (2 + k / 10), 6)) for k in range(41))
#: 0 to 180 degrees in 2-degree bins.
INCLINATION_EDGES: Final = tuple(float(e) for e in range(0, 181, 2))
#: Element sets older than this are marked in the table (SGP4 drifts kilometres a day).
STALE_DAYS: Final = 3.0
#: Every regime the catalog assigns, and objects without one.
REGIME_ORDER: Final = (*REGIMES, "Unknown")


@dataclass(frozen=True)
class Histogram:
    """Counts in bins [e0, e1), [e1, e2), ... [e(n-1), en] (the last one closed)."""

    edges: tuple[float, ...]
    counts: tuple[int, ...]
    below: int  # under the first edge
    above: int  # over the last edge
    unknown: int  # no value

    @property
    def total(self) -> int:
        return sum(self.counts) + self.below + self.above + self.unknown


def histogram(values: Sequence[float | None], edges: Sequence[float]) -> Histogram:
    known = np.array([v for v in values if v is not None], dtype=np.float64)
    lo, hi = edges[0], edges[-1]
    counts, _ = np.histogram(known[(known >= lo) & (known <= hi)], bins=np.asarray(edges))
    return Histogram(
        edges=tuple(edges),
        counts=tuple(int(c) for c in counts),
        below=int(np.count_nonzero(known < lo)),
        above=int(np.count_nonzero(known > hi)),
        unknown=len(values) - int(known.size),
    )


@dataclass(frozen=True)
class Population:
    total: int
    regimes: dict[str, int]  # every regime in REGIME_ORDER, zeros included
    altitude_low: Histogram
    altitude: Histogram
    inclination: Histogram
    stale: int  # element sets older than STALE_DAYS at ``now``
    median_altitude_km: float | None


def population(
    catalog: Catalog, snapshot_id: int, filters: Filters | None = None, now: float | None = None
) -> Population:
    """Statistics of the element sets in a snapshot that pass the filters."""
    at = now if now is not None else time.time()
    rows = catalog.columns(
        snapshot_id,
        filters,
        ("regime", "perigee_km", "apogee_km", "inclination_deg", "epoch_unix"),
        now=at,
    )
    regimes = dict.fromkeys(REGIME_ORDER, 0)
    altitudes: list[float | None] = []
    for row in rows:
        regimes[row["regime"] or "Unknown"] += 1
        perigee, apogee = row["perigee_km"], row["apogee_km"]
        altitudes.append(None if perigee is None or apogee is None else (perigee + apogee) / 2)
    known = [a for a in altitudes if a is not None]
    return Population(
        total=len(rows),
        regimes=regimes,
        altitude_low=histogram(altitudes, ALTITUDE_LOW_EDGES),
        altitude=histogram(altitudes, ALTITUDE_LOG_EDGES),
        inclination=histogram([row["inclination_deg"] for row in rows], INCLINATION_EDGES),
        stale=sum(1 for row in rows if at - row["epoch_unix"] > STALE_DAYS * 86_400),
        median_altitude_km=stats.median(known) if known else None,
    )


#: How many of the most crowded cells a scatter lists.
DENSEST: Final = 12


@dataclass(frozen=True)
class Cell:
    """A cell of the altitude-inclination plane and the objects in it."""

    altitude_min_km: float
    altitude_max_km: float
    inclination_min_deg: float
    inclination_max_deg: float
    count: int


@dataclass(frozen=True)
class Scatter:
    """Every object with a mean orbit, by NORAD number, and where they crowd."""

    total: int  # objects that pass the filters
    norad_id: tuple[int, ...]
    object_name: tuple[str, ...]
    inclination_deg: tuple[float, ...]
    mean_altitude_km: tuple[float, ...]
    densest_low: tuple[Cell, ...]  # 25-km x 2-degree cells of 100-2,000 km
    densest_all: tuple[Cell, ...]  # ten altitude bins per decade x 2 degrees

    @property
    def unknown(self) -> int:
        """Objects without a mean orbit, so without a place on the plane."""
        return self.total - len(self.norad_id)


def densest(
    altitudes: np.ndarray,
    inclinations: np.ndarray,
    altitude_edges: Sequence[float],
    limit: int = DENSEST,
) -> tuple[Cell, ...]:
    """The most crowded cells, most crowded first (ties: lower, then less inclined)."""
    counts, _, _ = np.histogram2d(
        altitudes, inclinations, bins=[np.asarray(altitude_edges), np.asarray(INCLINATION_EDGES)]
    )
    flat = counts.ravel()
    order = np.argsort(-flat, kind="stable")
    cells: list[Cell] = []
    width = len(INCLINATION_EDGES) - 1
    for index in order[:limit]:
        n = int(flat[index])
        if n == 0:
            break
        a, i = divmod(int(index), width)
        cells.append(
            Cell(
                altitude_min_km=float(altitude_edges[a]),
                altitude_max_km=float(altitude_edges[a + 1]),
                inclination_min_deg=float(INCLINATION_EDGES[i]),
                inclination_max_deg=float(INCLINATION_EDGES[i + 1]),
                count=n,
            )
        )
    return tuple(cells)


def scatter(
    catalog: Catalog, snapshot_id: int, filters: Filters | None = None, now: float | None = None
) -> Scatter:
    """Inclination and mean altitude of every element set that passes the filters."""
    rows = catalog.columns(
        snapshot_id,
        filters,
        ("norad_id", "object_name", "perigee_km", "apogee_km", "inclination_deg"),
        now=now if now is not None else time.time(),
    )
    placed = sorted(
        (
            (
                int(r["norad_id"]),
                str(r["object_name"]),
                float(r["inclination_deg"]),
                (r["perigee_km"] + r["apogee_km"]) / 2,
            )
            for r in rows
            if r["perigee_km"] is not None and r["apogee_km"] is not None
        ),
        key=lambda p: p[0],
    )
    inclinations = np.array([p[2] for p in placed], dtype=np.float64)
    altitudes = np.array([p[3] for p in placed], dtype=np.float64)
    return Scatter(
        total=len(rows),
        norad_id=tuple(p[0] for p in placed),
        object_name=tuple(p[1] for p in placed),
        inclination_deg=tuple(round(float(v), 3) for v in inclinations),
        mean_altitude_km=tuple(round(float(v), 1) for v in altitudes),
        densest_low=densest(altitudes, inclinations, ALTITUDE_LOW_EDGES),
        densest_all=densest(altitudes, inclinations, ALTITUDE_LOG_EDGES),
    )
