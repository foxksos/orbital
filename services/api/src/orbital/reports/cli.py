"""``orbital report …``: research reports that can be made again.

orbital report satellite NORAD_ID --out DIR_OR_ZIP    # track, J2; passes and a transfer if asked
orbital report population --out DIR_OR_ZIP            # a CelesTrak group's objects, filtered
orbital report regenerate REPORT --out DIR_OR_ZIP     # from the report's own inputs
orbital report check REPORT                           # make it again and compare every file

Exit codes: 0 ok, 1 ``check`` found a difference, 2 usage error, 4 the report
cannot be made or read.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import datetime
from pathlib import Path


def _when(text: str) -> datetime:
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not an ISO 8601 time") from None


def _ids(text: str) -> list[int]:
    try:
        return [int(part) for part in text.split(",")]
    except ValueError:
        raise argparse.ArgumentTypeError("comma-separated paper ids, such as 3,7") from None


def add_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    report = commands.add_parser("report", help="research reports").add_subparsers(
        dest="action", required=True
    )
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--out", type=Path, required=True, help="a new folder, or a .zip file")
    common.add_argument("--at", type=_when, help="the report's time, UTC, ISO 8601 (default: now)")
    common.add_argument("--title")
    common.add_argument("--notes", type=Path, help="a Markdown file to include near the top")
    common.add_argument("--cite", type=_ids, default=[], help="library paper ids: 3,7")

    one = report.add_parser("satellite", parents=[common], help="one catalog satellite")
    one.add_argument("norad_id", type=int)
    one.add_argument("--lat", type=float, help="a ground station: degrees, north positive")
    one.add_argument("--lon", type=float, help="degrees, east positive")
    one.add_argument("--height", type=float, default=0.0, help="metres above the ellipsoid")
    one.add_argument("--days", type=float, default=2.0)
    one.add_argument("--min-elevation", type=float, default=10.0)
    one.add_argument("--to", type=int, help="a NORAD number to transfer to (Lambert)")

    many = report.add_parser("population", parents=[common], help="a CelesTrak group's objects")
    many.add_argument("--group", default="active")
    many.add_argument("--regime")
    many.add_argument("--inclination", type=float, nargs=2, metavar=("MIN", "MAX"))
    many.add_argument("--altitude", type=float, nargs=2, metavar=("MIN_KM", "MAX_KM"))
    many.add_argument("--max-age-days", type=float)
    many.add_argument("--search", help="name, NORAD number or COSPAR id")

    again = report.add_parser("regenerate", help="make a report again from its own inputs")
    again.add_argument("report", type=Path)
    again.add_argument("--out", type=Path, required=True)
    check = report.add_parser("check", help="make a report again and compare every file")
    check.add_argument("report", type=Path)


def _spec(args: argparse.Namespace) -> dict[str, object]:
    spec: dict[str, object] = {
        "kind": args.action,
        "title": args.title,
        "at": args.at,
        "papers": args.cite,
        "notes": args.notes.read_text(encoding="utf-8") if args.notes else "",
    }
    if args.action == "satellite":
        spec["norad_id"] = args.norad_id
        if args.lat is not None:
            spec["station"] = {
                "lat_deg": args.lat,
                "lon_deg": args.lon,
                "height_m": args.height,
                "days": args.days,
                "min_elevation_deg": args.min_elevation,
            }
        if args.to is not None:
            spec["transfer"] = {"to": args.to}
        return spec
    low, high = args.inclination or (None, None)
    bottom, top = args.altitude or (None, None)
    return spec | {
        "group": args.group,
        "regime": args.regime,
        "inclination_min": low,
        "inclination_max": high,
        "altitude_min_km": bottom,
        "altitude_max_km": top,
        "max_age_days": args.max_age_days,
        "q": args.search,
    }


def run(args: argparse.Namespace, conn: sqlite3.Connection, directory: Path) -> int:
    # Matplotlib, Astropy and the API load only for a report.
    from pydantic import ValidationError

    from orbital.reports.build import build
    from orbital.reports.bundle import check, read_bundle, write_bundle
    from orbital.reports.inputs import SPEC, ReportError, freeze

    try:
        if args.action == "check":
            bundle = read_bundle(args.report)
            result = check(bundle, build(bundle.inputs()))
            for label, names in (
                ("differs when made again", result.changed),
                ("missing from the report", result.missing),
                ("edited since it was made", result.edited),
                ("not part of the report", result.extra),
            ):
                for name in names:
                    print(f"{label}: {name}")
            for name, (then, here) in result.software.items():
                print(f"made with {name} {then or '(none)'}, here {here or '(none)'}")
            if result.identical:
                print(f"identical: {result.files} files")
                return 0
            return 1
        if args.action == "regenerate":
            inputs = read_bundle(args.report).inputs()
        else:
            if args.action == "satellite" and (args.lat is None) != (args.lon is None):
                print("a ground station needs --lat and --lon", file=sys.stderr)
                return 2
            inputs = freeze(SPEC.validate_python(_spec(args)), conn, directory)
        files = build(inputs)
        write_bundle(files, args.out)
    except ValidationError as error:
        first = error.errors()[0]
        name = ".".join(str(part) for part in first["loc"][1:])
        print(f"{name}: {first['msg']}", file=sys.stderr)
        return 2
    except (ReportError, OSError, UnicodeDecodeError) as error:
        print(f"cannot: {error}", file=sys.stderr)
        return 4
    print(f"{len(files)} files written to {args.out}")
    return 0
