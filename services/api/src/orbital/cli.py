"""The ``orbital`` command: the local database and ingestion from public sources.

    orbital db status                 # where the data lives, schema version, counts
    orbital db migrate                # apply pending migrations
    orbital db backup FILE            # database, papers and downloads as .tar.gz (- for stdout)
    orbital db restore FILE           # into an empty data directory (- for stdin)
    orbital ingest sources            # each source, its rules and its current state
    orbital ingest fetch SOURCE URL   # one download, within the source's rules
    orbital ingest log [--source S]   # the download log
    orbital library …                 # the paper library (orbital library --help)
    orbital data …                    # the satellite catalog (orbital data --help)
    orbital analysis …                # SGP4 for catalog satellites (orbital analysis --help)
    orbital report …                  # reports that can be made again (orbital report --help)

Downloads happen only when a command asks for one (or a schedule runs it),
never when a page opens. Exit codes: 0 ok, 2 usage error, 3 refused by a
source's rules (nothing sent), 4 the request failed.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import httpx

from orbital.analysis import cli as analysis_cli
from orbital.catalog import cli as catalog_cli
from orbital.ingest import POLICIES, DisallowedURL, Downloader, FetchFailed, IngestError, Refused
from orbital.library import cli as library_cli
from orbital.reports import cli as reports_cli
from orbital.storage import data_dir, database_path, open_database, schema_version
from orbital.storage.backup import BackupError, backup, restore


def _time(seconds: float | None) -> str:
    if seconds is None:
        return "never"
    return datetime.fromtimestamp(seconds, UTC).strftime("%Y-%m-%d %H:%M:%S UTC")


def _duration(seconds: float) -> str:
    if seconds >= 3600:
        return f"{seconds / 3600:g} h"
    if seconds >= 60:
        return f"{seconds / 60:g} min"
    return f"{seconds:g} s"


def _db_status(directory: Path, conn: sqlite3.Connection) -> None:
    fetches = conn.execute("SELECT count(*) FROM fetches").fetchone()[0]
    print(f"data directory  {directory}")
    print(f"database        {database_path(directory)}")
    print(f"schema version  {schema_version(conn)}")
    print(f"download log    {fetches} entries")


def _backup(directory: Path, conn: sqlite3.Connection, name: str) -> int:
    # Messages go to stderr: standard output may be the backup.
    try:
        if name == "-":
            count = backup(conn, directory, sys.stdout.buffer)
            sys.stdout.buffer.flush()
        else:
            with open(name, "xb") as out:
                count = backup(conn, directory, out)
    except OSError as error:
        print(f"cannot back up: {error}", file=sys.stderr)
        return 4
    print(f"{count} files backed up", file=sys.stderr)
    return 0


def _restore(directory: Path, name: str) -> int:
    try:
        if name == "-":
            count = restore(sys.stdin.buffer, directory)
        else:
            with open(name, "rb") as source:
                count = restore(source, directory)
    except (BackupError, OSError) as error:
        print(f"cannot restore: {error}", file=sys.stderr)
        return 4
    print(f"{count} files restored into {directory}", file=sys.stderr)
    return 0


def _sources(downloader: Downloader) -> None:
    for name, policy in POLICIES.items():
        state = downloader.state(name)
        print(f"{policy.title} ({name})")
        print(f"  provides      {policy.provides}")
        print(f"  hosts         {', '.join(sorted(policy.hosts))} (https only)")
        print(
            f"  rules         one request per {_duration(policy.min_interval_s)}; "
            f"a URL is re-fetched after {_duration(policy.fresh_for_s)}; "
            f"pause {_duration(policy.server_error_pause_s)} after a server error"
        )
        print(f"  license       {policy.license}")
        print(f"  cite          {policy.citation}")
        print(f"  rules page    {policy.rules_url}")
        status = (
            f"paused until {_time(state.paused_until)}: {state.paused_reason}"
            if state.paused_until
            else "ready"
        )
        print(f"  state         {status}; last request {_time(state.last_request_at)}")


def _log(conn: sqlite3.Connection, source: str | None, limit: int) -> None:
    query = "SELECT * FROM fetches"
    params: tuple[object, ...] = ()
    if source:
        query += " WHERE source = ?"
        params = (source,)
    rows = conn.execute(query + " ORDER BY id DESC LIMIT ?", (*params, limit)).fetchall()
    if not rows:
        print("no downloads yet")
    for row in rows:
        status = f" HTTP {row['http_status']}" if row["http_status"] else ""
        size = f" {row['bytes']:,} B" if row["bytes"] is not None else ""
        digest = f" sha256:{row['sha256'][:12]}" if row["sha256"] else ""
        print(f"{_time(row['requested_at'])}  {row['source']:<9} {row['outcome']}{status}{size}")
        print(f"    {row['url']}{digest}")
        if row["detail"]:
            print(f"    {row['detail']}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="orbital", description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)

    db = commands.add_parser("db", help="the local database").add_subparsers(
        dest="action", required=True
    )
    db.add_parser("status", help="where the data lives, schema version and counts")
    db.add_parser("migrate", help="apply pending migrations")
    save = db.add_parser("backup", help="everything stored, as one .tar.gz")
    save.add_argument("file", help="a new file, or - for standard output")
    load = db.add_parser("restore", help="put a backup into an empty data directory")
    load.add_argument("file", help="the backup, or - for standard input")

    ingest = commands.add_parser("ingest", help="downloads from public sources").add_subparsers(
        dest="action", required=True
    )
    ingest.add_parser("sources", help="each source, its rules and its current state")
    fetch = ingest.add_parser("fetch", help="download one URL within the source's rules")
    fetch.add_argument("source", choices=sorted(POLICIES))
    fetch.add_argument("url")
    log = ingest.add_parser("log", help="the download log, newest first")
    log.add_argument("--source", choices=sorted(POLICIES))
    log.add_argument("--limit", type=int, default=20)
    library_cli.add_parser(commands)
    catalog_cli.add_parser(commands)
    analysis_cli.add_parser(commands)
    reports_cli.add_parser(commands)
    return parser


def main(argv: Sequence[str] | None = None, transport: httpx.BaseTransport | None = None) -> int:
    args = build_parser().parse_args(argv)
    directory = data_dir()
    if args.command == "db" and args.action == "restore":
        return _restore(directory, args.file)  # before a database is made there
    conn = open_database(directory)
    try:
        if args.command == "db" and args.action == "backup":
            return _backup(directory, conn, args.file)
        if args.command == "db":
            # open_database has already migrated.
            if args.action == "migrate":
                print(f"schema version {schema_version(conn)}")
            else:
                _db_status(directory, conn)
            return 0
        if args.command == "library":
            return library_cli.run(args, conn, directory, transport)
        if args.command == "data":
            return catalog_cli.run(args, conn, directory, transport)
        if args.command == "analysis":
            return analysis_cli.run(args, conn, directory, transport)
        if args.command == "report":
            return reports_cli.run(args, conn, directory)
        if args.action == "log":
            _log(conn, args.source, args.limit)
            return 0
        with Downloader(conn, directory, transport=transport) as downloader:
            if args.action == "sources":
                _sources(downloader)
                return 0
            try:
                result = downloader.fetch(args.source, args.url)
            except (DisallowedURL, Refused) as error:
                retry = ""
                if isinstance(error, Refused):
                    retry = f" (allowed again {_time(error.retry_at)})"
                print(f"refused: {error}{retry}", file=sys.stderr)
                return 3
            except FetchFailed as error:
                print(f"failed: {error}", file=sys.stderr)
                return 4
            except IngestError as error:
                print(f"error: {error}", file=sys.stderr)
                return 2
            print(f"{result.outcome}: {result.size:,} bytes, sha256 {result.sha256}")
            print(f"stored at {result.path}")
            return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
