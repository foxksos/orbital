"""``orbital data …``: the satellite catalog from a terminal.

orbital data groups                     # CelesTrak groups, snapshots, tracking
orbital data refresh [GROUP...]         # download now; no GROUP: the tracked ones that are due
orbital data track GROUP / untrack GROUP
orbital data list GROUP [--regime R] [--sort KEY] [--limit N]
orbital data export GROUP [--out FILE] [--regime R]   # CSV with provenance

A cron line refreshes the tracked groups as CelesTrak updates them (the
API does the same on its own while it runs):

    17 */2 * * *  cd services/api && uv run orbital data refresh
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx

from orbital.catalog.gp import REGIMES
from orbital.catalog.groups import GROUPS
from orbital.catalog.refresh import next_download_at, refresh_due, refresh_group
from orbital.catalog.store import _SORT_COLUMNS, Catalog, CatalogError, Filters, to_csv
from orbital.ingest import Downloader, FetchFailed, Refused


def add_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    data = commands.add_parser("data", help="the satellite catalog (CelesTrak)").add_subparsers(
        dest="action", required=True
    )
    data.add_parser("groups", help="groups, their newest snapshots, tracking")
    refresh = data.add_parser(
        "refresh", help="download groups (default: tracked ones that are due)"
    )
    refresh.add_argument("groups", nargs="*", choices=sorted(GROUPS), metavar="GROUP")
    for name, help_text in (("track", "refresh on schedule"), ("untrack", "stop refreshing")):
        sub = data.add_parser(name, help=help_text)
        sub.add_argument("group", choices=sorted(GROUPS), metavar="GROUP")
    for name in ("list", "export"):
        sub = data.add_parser(
            name, help="element sets" if name == "list" else "CSV with provenance"
        )
        sub.add_argument("group", choices=sorted(GROUPS), metavar="GROUP")
        sub.add_argument("--regime", choices=[*REGIMES, "Unknown"])
        sub.add_argument("--sort", choices=sorted(_SORT_COLUMNS), default="name")
        if name == "list":
            sub.add_argument("--limit", type=int, default=25)
        else:
            sub.add_argument("--out", type=Path)


def _when(seconds: float | None) -> str:
    if seconds is None:
        return "now"
    return datetime.fromtimestamp(seconds, UTC).strftime("%Y-%m-%d %H:%M UTC")


def run(
    args: argparse.Namespace,
    conn: sqlite3.Connection,
    directory: Path,
    transport: httpx.BaseTransport | None,
) -> int:
    catalog = Catalog(conn, directory)
    action = args.action
    if action == "groups":
        tracked = set(catalog.tracked())
        for name, group in GROUPS.items():
            latest = catalog.latest(name)
            status = f"{latest.objects} objects, {_when(latest.downloaded_at)}" if latest else "-"
            mark = "*" if name in tracked else " "
            print(f"{mark} {name:20} {group.title[:40]:40} {status}")
        print("* refreshed on schedule (orbital data track GROUP)")
        return 0
    if action in ("track", "untrack"):
        catalog.track(args.group, action == "track")
        print(f"{args.group}: {'tracked' if action == 'track' else 'not tracked'}")
        return 0
    if action in ("list", "export"):
        latest = catalog.latest(args.group)
        if latest is None:
            print(
                f"no snapshot of {args.group} yet: orbital data refresh {args.group}",
                file=sys.stderr,
            )
            return 4
        rows, total = catalog.query(
            latest.id,
            Filters(regime=args.regime),
            sort=args.sort,
            limit=args.limit if action == "list" else 1_000_000,
        )
        if action == "export":
            text = to_csv(latest, rows)
            if args.out:
                args.out.write_text(text, encoding="utf-8")
                print(f"{len(rows)} element sets written to {args.out}")
            else:
                print(text, end="")
            return 0
        print(f"{total} objects in snapshot {latest.id} ({_when(latest.downloaded_at)})")
        for r in rows:
            heights = (
                f"{r.perigee_km:8.1f} x {r.apogee_km:8.1f} km" if r.perigee_km is not None else "-"
            )
            print(
                f"{r.norad_id:>7} {r.object_name[:28]:28} {r.regime or '?':5} {heights}  "
                f"i={r.inclination_deg:6.2f}  epoch {r.epoch[:19]}"
            )
        return 0

    # refresh
    if not args.groups:
        results = refresh_due(directory, transport)
        for result in results:
            print(result.message)
        if not results:
            due = {g: _when(next_download_at(conn, g)) for g in catalog.tracked()}
            print("nothing due" + "".join(f"; {g} at {t}" for g, t in due.items()))
        return 0
    code = 0
    with Downloader(conn, directory, transport=transport) as downloader:
        for group in args.groups:
            try:
                print(refresh_group(catalog, downloader, group).message)
            except Refused as error:
                print(f"refused: {error}", file=sys.stderr)
                return 3
            except (FetchFailed, CatalogError) as error:
                print(f"! {group}: {error}", file=sys.stderr)
                code = 4
    return code
