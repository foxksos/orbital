"""Population statistics of a catalog snapshot: how many objects, how high, how inclined.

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
