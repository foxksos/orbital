"""``orbital analysis …``: SGP4 for satellites in the catalog.

orbital analysis where NORAD_ID                        # position now (or --at TIME)
orbital analysis passes NORAD_ID --lat L --lon L      # passes over a ground station
orbital analysis validate-iss [--figure F.svg]        # SGP4 against NASA's ISS ephemeris

The element set is the newest one in the catalog for that satellite: run
``orbital data refresh GROUP`` first.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path
from typing import cast

import httpx
import numpy as np
from astropy.time import Time

from orbital.analysis import frames
from orbital.analysis.oem import Oem, OemError, parse_oem
from orbital.analysis.passes import MAX_PASS_DAYS, find_passes
from orbital.analysis.propagation import (
    PropagationError,
    epoch_age_days,
    omm_fields,
    propagate,
    satrec,
)
from orbital.analysis.validation import Comparison, compare
from orbital.catalog.gp import GpRecord
from orbital.catalog.store import Catalog, Snapshot
from orbital.ingest import Downloader, FetchFailed, Refused

ISS_NORAD_ID = 25544
ISS_OEM_URL = (
    "https://nasa-public-data.s3.amazonaws.com/iss-coords/current/ISS_OEM/ISS.OEM_J2K_EPH.txt"
)


def add_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    analysis = commands.add_parser("analysis", help="SGP4 for catalog satellites").add_subparsers(
        dest="action", required=True
    )
    where = analysis.add_parser("where", help="a satellite's position")
    where.add_argument("norad_id", type=int)
    where.add_argument("--at", help="UTC time, ISO 8601 (default: now)")
    passes = analysis.add_parser("passes", help="passes over a ground station")
    passes.add_argument("norad_id", type=int)
    passes.add_argument("--lat", type=float, required=True, help="degrees, north positive")
    passes.add_argument("--lon", type=float, required=True, help="degrees, east positive")
    passes.add_argument("--height", type=float, default=0.0, help="metres above the ellipsoid")
    passes.add_argument("--days", type=float, default=2.0)
    passes.add_argument("--min-elevation", type=float, default=10.0)
    validate = analysis.add_parser("validate-iss", help="SGP4 against NASA's ISS ephemeris")
    validate.add_argument(
        "--figure",
        type=Path,
        help="also draw the comparison to this file (.svg or .png)",
    )


def run(
    args: argparse.Namespace,
    conn: sqlite3.Connection,
    directory: Path,
    transport: httpx.BaseTransport | None,
) -> int:
    catalog = Catalog(conn, directory)
    norad_id = ISS_NORAD_ID if args.action == "validate-iss" else args.norad_id
    found = catalog.element_set(norad_id)
    if found is None:
        print(
            f"no element set for {norad_id} in the catalog: orbital data refresh GROUP first",
            file=sys.stderr,
        )
        return 4
    record, snapshot = found
    print(
        f"{record.object_name} ({norad_id}): element set of {record.epoch[:19]}Z, "
        f"snapshot {snapshot.id} (download #{snapshot.fetch_id})"
    )
    try:
        sat = satrec(omm_fields(record))
        if args.action == "where":
            at = Time(args.at or Time.now().isot, scale="utc")
            state = propagate(sat, Time([at.isot], scale="utc"))
            where = frames.geodetic(frames.itrs(state.times, state.r_km))
            age = float(epoch_age_days(sat, state.times)[0])
            speed = float(np.linalg.norm(state.v_km_s[0]))
            print(
                f"{at.isot[:19]}Z: lat {where.lat_deg[0]:.3f}°, lon {where.lon_deg[0]:.3f}°, "
                f"height {where.height_km[0]:.1f} km, speed {speed:.3f} km/s"
            )
            print(f"element set age {age:.2f} days; SGP4 accuracy: ~1 km at epoch, a few km a day")
            return 0
        if args.action == "passes":
            days = min(args.days, MAX_PASS_DAYS)
            station = frames.Station(args.lat, args.lon, args.height)
            found_passes = find_passes(sat, station, Time.now(), days, args.min_elevation)
            print(
                f"{len(found_passes)} passes above {args.min_elevation:g}° in {days:g} days (UTC):"
            )
            for p in found_passes:
                rise = p.rise.strftime("%Y-%m-%d %H:%M:%S") if p.rise else "(already up)"
                set_ = p.set.strftime("%H:%M:%S") if p.set else "(still up)"
                print(
                    f"  {rise}  max {p.max_elevation_deg:5.1f}° at {p.culmination:%H:%M:%S} "
                    f"az {p.culmination_azimuth_deg:5.1f}°  set {set_}"
                )
            return 0
    except PropagationError as error:
        print(f"SGP4 cannot propagate this element set: {error}", file=sys.stderr)
        return 4

    # validate-iss
    if args.figure is not None and args.figure.suffix.lower() not in (".svg", ".png"):
        print(f"cannot draw {args.figure.name}: the figure is .svg or .png", file=sys.stderr)
        return 2
    with Downloader(conn, directory, transport=transport) as downloader:
        try:
            result = downloader.fetch("nasa-iss", ISS_OEM_URL)
        except Refused as error:
            print(f"refused: {error}", file=sys.stderr)
            return 3
        except FetchFailed as error:
            print(f"failed: {error}", file=sys.stderr)
            return 4
    try:
        oem = parse_oem(result.read_bytes().decode("utf-8"))
        comparison = compare(sat, oem)
    except (OemError, PropagationError) as error:
        print(f"cannot compare: {error}", file=sys.stderr)
        return 4
    print(f"NASA ephemeris created {oem.creation_date} by {oem.originator}", end="")
    print(f" (download #{result.fetch_id})")
    print("element-set age (days)    n   RMS km   max km   radial  in-track  cross (RMS km)")
    for low, high in ((-2, -1), (-1, 0), (0, 1), (1, 2), (2, 4), (4, 8), (8, 16)):
        keep = (comparison.age_days >= low) & (comparison.age_days < high)
        if not keep.any():
            continue

        def rms(x: np.ndarray, keep: np.ndarray = keep) -> float:
            return float(np.sqrt(np.mean(x[keep] ** 2)))

        print(
            f"  {low:+3d} to {high:+3d}          {int(keep.sum()):5d} "
            f"{rms(comparison.distance_km):8.2f} {float(comparison.distance_km[keep].max()):8.2f} "
            f"{rms(comparison.radial_km):8.2f} {rms(comparison.in_track_km):9.2f} "
            f"{rms(comparison.cross_track_km):6.2f}"
        )
    if args.figure is not None:
        return _figure(args.figure, comparison, record, snapshot, oem, result.fetch_id)
    return 0


def _figure(
    path: Path, comparison: Comparison, record: GpRecord, snapshot: Snapshot, oem: Oem, fetch: int
) -> int:
    fmt = path.suffix.lower().lstrip(".")
    from orbital.figures import canvas
    from orbital.figures.validation import iss_check

    source = (
        f"{record.object_name} (NORAD {record.norad_id}): element set of {record.epoch[:16]} UTC "
        f"from CelesTrak group “{snapshot.group_name}”, snapshot {snapshot.id} (download "
        f"#{snapshot.fetch_id}). NASA's ISS ephemeris (OEM) created {oem.creation_date} by "
        f"{oem.originator} (download #{fetch}). SGP4 in GCRS via Astropy. Drawn by ORBITAL."
    )
    path.write_bytes(canvas.render(iss_check(comparison, source), cast(canvas.Format, fmt)))
    print(f"figure: {path}")
    return 0
