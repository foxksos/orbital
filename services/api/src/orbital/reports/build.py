"""From a report's recorded inputs to its files, and from nothing else.

The inputs go into a private in-memory database under their own snapshot and
download numbers, and the report asks the API's own functions there, so it
shows what the app shows. No clock, no network, no live database.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Final

from fastapi import HTTPException, Request
from matplotlib.figure import Figure

from orbital.analysis.passes import MAX_TRACK_MINUTES
from orbital.api import analysis
from orbital.api import catalog as catalog_api
from orbital.api import figures as draw
from orbital.catalog.gp import GpRecord
from orbital.catalog.store import Catalog
from orbital.core.model_card import DISCLAIMER
from orbital.figures import population, satellite
from orbital.ingest import POLICIES
from orbital.library import bibtex
from orbital.reports import bundle
from orbital.reports import markdown as md
from orbital.reports.inputs import Inputs, PopulationSpec, ReportError, SatelliteSpec
from orbital.storage.db import connect, migrate

#: What the figures call the moment the report speaks of.
MARK: Final = "report time"


class _Report:
    """The files so far, and the report's text."""

    def __init__(self, title: str) -> None:
        self.files: dict[str, bytes] = {}
        self.parts: list[str] = [f"# {md.escape(title)}"]

    def add(self, *text: str) -> None:
        self.parts += [t for t in text if t]

    def figure(self, name: str, alt: str, make: Callable[[], Figure]) -> None:
        self.files[f"figures/{name}.svg"] = draw.render(make, "svg")
        self.add(f"![{md.escape(alt)}](figures/{name}.svg)")

    def data(self, name: str, what: str, content: bytes) -> None:
        self.files[f"data/{name}.csv"] = content
        self.add(f"{what}: [data/{name}.csv](data/{name}.csv).")


def _database(inputs: Inputs) -> sqlite3.Connection:
    conn = connect(Path(":memory:"))
    migrate(conn)
    catalog = Catalog(conn, Path("."))
    for snapshot in inputs.recorded.snapshots:
        records: list[GpRecord] = [r for i, r in inputs.element_sets if i == snapshot.id]
        catalog.restore(snapshot.snapshot(), snapshot.license, records)
    return conn


def _request() -> Request:
    """What the endpoint functions read from a request: where the data lives (nowhere)."""
    state = SimpleNamespace(data_dir=Path("."))
    return Request({"type": "http", "app": SimpleNamespace(state=state)})


def build(inputs: Inputs) -> dict[str, bytes]:
    """Every file of the report, by its path in the bundle."""
    spec = inputs.recorded.report
    report = _Report(spec.title or "Report")
    try:
        conn = _database(inputs)
    except sqlite3.Error as error:
        raise ReportError(f"the recorded inputs do not fit together: {error}") from error
    try:
        if isinstance(spec, SatelliteSpec):
            assumptions = _satellite(report, inputs, spec, conn)
        else:
            assumptions = _population(report, inputs, spec, conn)
    except HTTPException as error:
        detail: Any = error.detail
        message = detail[0]["msg"] if isinstance(detail, list) and detail else str(detail)
        raise ReportError(message) from error
    finally:
        conn.close()
    _ending(report, inputs, assumptions)
    files = report.files
    files["report.md"] = ("\n\n".join(report.parts) + "\n").encode()
    files[bundle.REPORT_JSON] = inputs.report_json().encode()
    files[bundle.ELEMENT_SETS] = inputs.element_sets_csv().encode()
    files[bundle.MANIFEST] = bundle.manifest(files)
    return files


def _opening(report: _Report, spec: SatelliteSpec | PopulationSpec, what: str) -> None:
    assert spec.at is not None
    report.add(
        f"{what}, as of **{md.utc(spec.at, seconds=True)}**. Made by ORBITAL from the inputs "
        "recorded in this folder."
    )
    if spec.notes.strip():
        report.add("## Notes", spec.notes.strip())


def _downloads(inputs: Inputs) -> str:
    return md.table(
        ["CelesTrak group", "Snapshot", "Downloaded", "Objects", "Download", "SHA-256"],
        [
            [
                md.escape(s.group_name),
                str(s.id),
                md.utc(s.downloaded_at),
                md.number(s.objects),
                f"#{s.fetch_id}",
                f"`{s.sha256[:16]}…`",
            ]
            for s in inputs.recorded.snapshots
        ],
    )


# ---------------------------------------------------------------- one satellite


def _satellite(
    report: _Report, inputs: Inputs, spec: SatelliteSpec, conn: sqlite3.Connection
) -> list[str]:
    at = spec.at
    if at is None:
        raise ReportError("inputs/report.json: report.at is missing.")
    norad, request = spec.norad_id, _request()
    state = analysis.state(norad, request, conn, at)
    es = state.element_set
    _opening(report, spec, f"{md.escape(es.object_name)} (NORAD {norad}) propagated with SGP4")

    height = (
        "none (SGP4 rejects this element set)"
        if es.perigee_km is None or es.apogee_km is None
        else f"{md.number(es.perigee_km, 1)} by {md.number(es.apogee_km, 1)} km"
    )
    period = "–" if es.period_min is None else f"{es.period_min:.2f} min"
    report.add(
        "## Element set",
        md.table(
            ["Quantity", "Value"],
            [
                ["International designator", md.escape(es.object_id or "none")],
                ["Regime", es.regime or "unknown"],
                ["Epoch", md.utc(es.epoch, seconds=True)],
                ["Age at the report's time", f"{state.age_days:.2f} days"],
                ["Mean perigee by apogee height", height],
                ["Inclination", f"{es.inclination_deg:.4f}°"],
                ["Period", period],
            ],
        ),
    )
    ground = state.ground
    report.add(
        "## Position",
        f"At {md.utc(at, seconds=True)} it is over "
        f"**{satellite.latlon(ground.lat_deg, ground.lon_deg)}** at a height of "
        f"**{md.number(ground.height_km, 1)} km** above the WGS-84 ellipsoid, moving at "
        f"{state.speed_km_s:.3f} km/s (TEME).",
    )

    # The satellite page's window: the last orbit and the next two, up to three days.
    minutes = min(3 * (es.period_min or 60.0), float(MAX_TRACK_MINUTES))
    step = float(round(min(120.0, max(20.0, minutes * 60 / 540))))
    before = min(es.period_min or 60.0, minutes / 3)
    start = (at - timedelta(minutes=before)).replace(microsecond=0)
    track = analysis.track(norad, request, conn, start, minutes, step)
    heights = [p.height_km for p in track.points]
    place = (spec.station.lat_deg, spec.station.lon_deg) if spec.station else None
    report.add("## Ground track")
    report.figure(
        "ground-track",
        f"Ground track of {es.object_name} on a world map",
        lambda: satellite.ground_track(track, ground, place, draw.track_source(track, "map"), MARK),
    )
    report.figure(
        "height",
        f"Height of {es.object_name} over the same time",
        lambda: satellite.height(track, ground, draw.track_source(track, "height"), MARK),
    )
    report.add(
        f"Over this window its height runs from {md.number(min(heights), 1)} to "
        f"{md.number(max(heights), 1)} km."
    )
    report.data(
        "track",
        f"Every point ({md.number(len(track.points))}, {step:g} s apart)",
        md.csv_text(
            ["time_utc", "lat_deg", "lon_deg", "height_km"],
            [
                [
                    md.iso(p.time),
                    md.fixed(p.lat_deg, 4),
                    md.fixed(p.lon_deg, 4),
                    md.fixed(p.height_km, 3),
                ]
                for p in track.points
            ],
        ),
    )
    notes = [state.model.propagator + ".", state.model.frames + ".", state.model.accuracy]
    notes.append(f"Earth orientation: {state.model.earth_orientation}.")
    if spec.station is not None:
        notes += _passes(report, spec, request, conn)
    notes += _drift(report, norad, request, conn)
    if spec.transfer is not None:
        notes += _transfer(report, spec, request, conn)
    return notes


def _clock(value: Any, missing: str) -> str:
    return missing if value is None else md.utc(value, seconds=True)[:-4]


def _passes(
    report: _Report, spec: SatelliteSpec, request: Request, conn: sqlite3.Connection
) -> list[str]:
    s = spec.station
    assert s is not None
    data = analysis.passes(
        spec.norad_id,
        request,
        conn,
        s.lat_deg,
        s.lon_deg,
        s.height_m,
        s.min_elevation_deg,
        s.days,
        spec.at,
    )
    n = len(data.passes)
    report.add(
        "## Passes over the ground station",
        f"**{n} pass{'' if n == 1 else 'es'}** above {s.min_elevation_deg:g}° over "
        f"{satellite.latlon(s.lat_deg, s.lon_deg)} ({s.height_m:g} m) in the {s.days:g} days "
        "from the report's time.",
    )
    report.figure(
        "passes",
        "The highest elevation of each pass over the station",
        lambda: satellite.passes(data, draw.passes_source(data)),
    )
    if data.passes:
        report.add(
            md.table(
                ["Rises (UTC)", "Highest at (UTC)", "Sets (UTC)", "Highest", "Toward", "Range"],
                [
                    [
                        _clock(p.rise, "already up"),
                        _clock(p.culmination, ""),
                        _clock(p.set, "still up"),
                        f"{p.max_elevation_deg:.1f}°",
                        f"{p.culmination_azimuth_deg:.0f}°",
                        f"{md.number(p.range_at_culmination_km)} km",
                    ]
                    for p in data.passes
                ],
                left=3,
            )
        )
    report.data(
        "passes",
        "The same with azimuths, durations and element set ages",
        md.csv_text(
            [
                "rise_utc",
                "rise_azimuth_deg",
                "culmination_utc",
                "max_elevation_deg",
                "culmination_azimuth_deg",
                "range_at_culmination_km",
                "set_utc",
                "set_azimuth_deg",
                "duration_s",
                "element_set_age_days",
            ],
            [
                [
                    md.iso(p.rise),
                    md.fixed(p.rise_azimuth_deg, 1),
                    md.iso(p.culmination),
                    md.fixed(p.max_elevation_deg, 2),
                    md.fixed(p.culmination_azimuth_deg, 1),
                    md.fixed(p.range_at_culmination_km, 1),
                    md.iso(p.set),
                    md.fixed(p.set_azimuth_deg, 1),
                    md.fixed(p.duration_s, 0),
                    md.fixed(p.age_days, 3),
                ]
                for p in data.passes
            ],
        ),
    )
    return data.notes


def _drift(report: _Report, norad: int, request: Request, conn: sqlite3.Connection) -> list[str]:
    data = analysis.drift(norad, request, conn)

    def rate(value: float) -> str:
        return f"{md.number(value, 4)} °/day"

    def turn(days: float | None) -> str:
        return "stands still" if days is None else f"{md.number(days, 1)} days"

    report.add(
        "## How J2 turns the orbit",
        md.table(
            ["Mean rate", "J2, first order", "SGP4's own", "A full turn"],
            [
                [
                    "Ascending node",
                    rate(data.j2.raan_deg_per_day),
                    rate(data.sgp4.raan_deg_per_day),
                    turn(data.j2.nodal_cycle_days),
                ],
                [
                    "Perigee",
                    rate(data.j2.arg_perigee_deg_per_day),
                    rate(data.sgp4.arg_perigee_deg_per_day),
                    turn(data.j2.apsidal_cycle_days),
                ],
            ],
        ),
    )
    sso = data.sun.sun_synchronous_inclination_deg
    report.add(
        ("It is sun-synchronous. " if data.sun.sun_synchronous else "It is not sun-synchronous. ")
        + (
            "No orbit of this size is."
            if sso is None
            else f"An orbit of its mean size and shape would be at {sso:.2f}°."
        )
    )
    report.figure(
        "drift",
        "J2's rates against inclination, this orbit marked",
        lambda: satellite.drift(data, draw.drift_source(data)),
    )
    curves = data.curves
    report.data(
        "drift",
        "The curves",
        md.csv_text(
            ["inclination_deg", "node_deg_per_day", "perigee_deg_per_day"],
            [
                [md.fixed(i, 0), md.fixed(node, 6), md.fixed(perigee, 6)]
                for i, node, perigee in zip(
                    curves.inclination_deg,
                    curves.raan_deg_per_day,
                    curves.arg_perigee_deg_per_day,
                    strict=True,
                )
            ],
        ),
    )
    return data.notes


def _transfer(
    report: _Report, spec: SatelliteSpec, request: Request, conn: sqlite3.Connection
) -> list[str]:
    ask = spec.transfer
    assert ask is not None
    data = analysis.transfer(
        spec.norad_id,
        request,
        conn,
        ask.to,
        ask.depart or spec.at,
        ask.tof_min_s,
        ask.tof_max_s,
        96,
    )
    target = data.to_element_set
    report.add(f"## Transfer to {md.escape(target.object_name)} (Lambert)")
    best = data.best
    if best is not None:
        report.add(
            f"Leaving {md.utc(data.depart)}, the least Δv is "
            f"**{md.number(best.delta_v_ms, 1)} m/s** ({md.number(best.delta_v1_ms, 1)} leaving, "
            f"{md.number(best.delta_v2_ms, 1)} arriving), arriving "
            f"{md.utc(best.arrival)} after {best.tof_s / 3_600:.2f} h. The arc's lowest point is "
            f"{md.number(best.min_altitude_km)} km up."
        )
    elif data.points:
        report.add("No arc in this window stays above the atmosphere.")
    else:
        report.add(f"There is no arc for any of the {data.failed} flight times.")
    report.figure(
        "transfer",
        f"Δv to reach {target.object_name} against flight time",
        lambda: satellite.transfer(data, draw.transfer_source(data)),
    )
    report.data(
        "transfer",
        f"Every flight time with an arc ({len(data.points)} of {len(data.points) + data.failed})",
        md.csv_text(
            [
                "tof_s",
                "arrival_utc",
                "delta_v_ms",
                "delta_v_leaving_ms",
                "delta_v_arriving_ms",
                "whole_turns",
                "branch",
                "transfer_angle_deg",
                "min_altitude_km",
                "above_atmosphere",
            ],
            [
                [
                    md.fixed(p.tof_s, 1),
                    md.iso(p.arrival),
                    md.fixed(p.delta_v_ms, 2),
                    md.fixed(p.delta_v1_ms, 2),
                    md.fixed(p.delta_v2_ms, 2),
                    p.revolutions,
                    p.branch,
                    md.fixed(p.transfer_angle_deg, 2),
                    md.fixed(p.min_altitude_km, 1),
                    "yes" if p.safe else "no",
                ]
                for p in data.points
            ],
        ),
    )
    return data.notes


# ---------------------------------------------------------------- a population


def _population(
    report: _Report, inputs: Inputs, spec: PopulationSpec, conn: sqlite3.Connection
) -> list[str]:
    if spec.at is None:
        raise ReportError("inputs/report.json: report.at is missing.")
    filters = spec.filters()
    query = catalog_api._Query(
        group=spec.group, snapshot=spec.snapshot, filters=filters, now=spec.at.timestamp()
    )
    request = _request()
    stats = catalog_api.catalog_statistics(request, conn, query)
    points = catalog_api.catalog_scatter(request, conn, query)
    source = draw.catalog_source(stats.snapshot, filters)
    _opening(report, spec, f"The objects of CelesTrak's group “{md.escape(spec.group)}”")
    median = (
        ""
        if stats.median_altitude_km is None
        else f" Their median mean altitude is {md.number(stats.median_altitude_km, 1)} km."
    )
    report.add(
        "## Selection",
        f"**{md.number(stats.total)} of {md.number(stats.snapshot.objects)} objects** in "
        f"snapshot {stats.snapshot.id}. {md.escape(draw.filters_text(filters))}{median} "
        f"{md.number(stats.stale)} element sets are older than 3 days at the report's time.",
        f"Every one of them, as used here: [{bundle.ELEMENT_SETS}]({bundle.ELEMENT_SETS}).",
    )

    def share(count: int) -> str:
        return f"{100 * count / stats.total:.1f} %" if stats.total else "–"

    report.add(
        "## Regimes",
        md.table(
            ["Regime", "Definition", "Objects", "Share"],
            [[r.regime, r.definition, md.number(r.count), share(r.count)] for r in stats.regimes],
            left=2,
        ),
    )
    report.figure(
        "regimes",
        "Objects per orbital regime",
        lambda: draw.population_figure(stats, "regimes", "low", source),
    )
    report.data(
        "regimes",
        "As data",
        md.csv_text(["regime", "objects"], [[r.regime, r.count] for r in stats.regimes]),
    )

    def histogram(name: str, h: catalog_api.HistogramOut, unit: str) -> None:
        rows: list[list[object]] = [["", md.fixed(h.edges[0], 3), h.below]] if h.below else []
        rows += [
            [md.fixed(a, 3), md.fixed(b, 3), n]
            for a, b, n in zip(h.edges, h.edges[1:], h.counts, strict=False)
        ]
        rows += [[md.fixed(h.edges[-1], 3), "", h.above]] if h.above else []
        rows += [["", "", h.unknown]] if h.unknown else []
        report.data(
            name,
            "Every bin (a missing edge: beyond the bins; both missing: no mean orbit)",
            md.csv_text([f"from_{unit}", f"to_{unit}", "objects"], rows),
        )

    report.add("## Inclination")
    report.figure(
        "inclination",
        "Objects by inclination",
        lambda: draw.population_figure(stats, "inclination", "low", source),
    )
    histogram("inclination", stats.inclination, "deg")
    report.add("## Mean altitude")
    report.figure(
        "altitude-low",
        "Low orbits by mean altitude",
        lambda: draw.population_figure(stats, "altitude", "low", source),
    )
    histogram("altitude-low", stats.altitude_low, "km")
    report.figure(
        "altitude-all",
        "Every orbit by mean altitude",
        lambda: draw.population_figure(stats, "altitude", "all", source),
    )
    histogram("altitude-all", stats.altitude, "km")

    report.add("## Where they crowd")
    report.figure(
        "scatter",
        "Inclination against mean altitude",
        lambda: population.scatter(points, "low" if points.densest_low else "all", source),
    )
    cells = points.densest_low or points.densest_all
    if cells:
        report.add(
            md.table(
                ["Mean altitude", "Inclination", "Objects", "Share"],
                [
                    [
                        f"{md.number(c.altitude_min_km)}–{md.number(c.altitude_max_km)} km",
                        f"{c.inclination_min_deg:g}–{c.inclination_max_deg:g}°",
                        md.number(c.count),
                        share(c.count),
                    ]
                    for c in cells
                ],
                left=2,
            )
        )
    return [stats.model]


# ---------------------------------------------------------------- the end of every report


def _ending(report: _Report, inputs: Inputs, assumptions: list[str]) -> None:
    report.add(
        "## Assumptions and limits",
        md.bullets(md.escape(a) for a in dict.fromkeys([*assumptions, DISCLAIMER])),
    )
    celestrak = POLICIES["celestrak"]
    licenses = dict.fromkeys(s.license for s in inputs.recorded.snapshots if s.license)
    report.add(
        "## Data",
        _downloads(inputs),
        f"Source: {md.escape(celestrak.citation)}. "
        + " ".join(md.escape(text) for text in licenses),
    )
    if inputs.recorded.papers:
        papers = bibtex.keyed(p.paper() for p in inputs.recorded.papers)
        report.files["references.bib"] = "\n".join(
            bibtex.entry(paper, key) for key, paper in papers
        ).encode()
        report.add(
            "## References",
            "\n".join(f"{n}. {md.reference(p, k)}" for n, (k, p) in enumerate(papers, start=1)),
            "BibTeX: [references.bib](references.bib).",
        )
    made_with = ", ".join(f"{name} {v}" for name, v in bundle.software().items())
    report.add(
        "## Making this report again",
        "`inputs/` holds everything this report was made from: what was asked, the element sets "
        "exactly as used, the downloads they came from and the papers cited. It needs no "
        "network and no database.",
        "```bash\norbital report check FOLDER_OR_ZIP\n```",
        "makes it again and compares every file. "
        f"`{bundle.MANIFEST}` lists each file's checksum. Made with: {md.escape(made_with)}.",
    )
