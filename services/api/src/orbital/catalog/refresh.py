"""Refreshing groups from CelesTrak, on request and on schedule.

Every download goes through ``orbital.ingest.Downloader``, so CelesTrak's
rules hold: one download per group per 2-hour update (a request inside the
window is answered from the local copy), stop after 301/403/404, pause after
server errors. The scheduler refreshes only the groups the user tracks, and
only once a new download is allowed, so it never piles "served locally" or
"refused" entries into the download log.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import httpx

from orbital.catalog.gp import GpError, parse_omm_csv
from orbital.catalog.groups import GROUPS, group_url
from orbital.catalog.store import Catalog, CatalogError, Snapshot
from orbital.ingest import Downloader, IngestError, source_state
from orbital.ingest.sources import CELESTRAK
from orbital.storage import connect, database_path

logger = logging.getLogger(__name__)

#: How often the scheduler looks for tracked groups that are due.
CHECK_EVERY_S: Final = 300.0
#: Wait after startup before the first look (let the app finish starting).
FIRST_CHECK_AFTER_S: Final = 15.0


@dataclass(frozen=True)
class RefreshResult:
    snapshot: Snapshot
    created: bool  # False: CelesTrak's data had not changed since the last snapshot
    outcome: str  # the download log's outcome: downloaded, not_modified or cached
    message: str


def _first_download(conn: sqlite3.Connection, url: str, sha256: str) -> sqlite3.Row | None:
    row: sqlite3.Row | None = conn.execute(
        "SELECT id, requested_at FROM fetches WHERE url = ? AND sha256 = ? "
        "AND outcome = 'downloaded' ORDER BY requested_at LIMIT 1",
        (url, sha256),
    ).fetchone()
    return row


def refresh_group(catalog: Catalog, downloader: Downloader, group: str) -> RefreshResult:
    """Download a group (within CelesTrak's rules) and keep new content as a snapshot."""
    if group not in GROUPS:
        raise CatalogError(f"unknown CelesTrak group {group!r}")
    url = group_url(group)
    result = downloader.fetch("celestrak", url)  # raises Refused, FetchFailed
    existing = catalog.find(group, result.sha256)
    if existing is not None:
        when = (
            "unchanged since" if result.outcome != "cached" else "downloaded less than 2 h ago, at"
        )
        return RefreshResult(
            existing, False, result.outcome, f"{GROUPS[group].title}: {when} snapshot {existing.id}"
        )
    try:
        records = parse_omm_csv(result.read_bytes())
    except GpError as error:
        raise CatalogError(f"CelesTrak's {group} data could not be read: {error}") from error
    if not records:
        raise CatalogError(f"CelesTrak sent no element sets for {group}")
    # Provenance: the download that first brought this content (a copy
    # served locally later points back to it).
    first = _first_download(catalog.conn, url, result.sha256)
    fetch_id, downloaded_at = (
        (int(first["id"]), float(first["requested_at"]))
        if first is not None
        else (result.fetch_id, time.time())
    )
    snapshot = catalog.add_snapshot(
        group,
        fetch_id=fetch_id,
        url=url,
        sha256=result.sha256,
        downloaded_at=downloaded_at,
        records=records,
    )
    catalog.prune(group)
    return RefreshResult(
        snapshot,
        True,
        result.outcome,
        f"{GROUPS[group].title}: new snapshot {snapshot.id} with {snapshot.objects} objects",
    )


def next_download_at(
    conn: sqlite3.Connection, group: str, now: float | None = None
) -> float | None:
    """When CelesTrak's rules next allow a download of the group (None: now)."""
    now = time.time() if now is None else now
    policy = CELESTRAK
    url = group_url(group)
    allowed = now
    last_ok = conn.execute(
        "SELECT max(requested_at) FROM fetches WHERE url = ? "
        "AND outcome IN ('downloaded', 'not_modified')",
        (url,),
    ).fetchone()[0]
    if last_ok is not None:
        allowed = max(allowed, last_ok + policy.fresh_for_s)
    stopped = conn.execute(
        "SELECT requested_at, http_status FROM fetches WHERE url = ? AND outcome = 'http_error' "
        "ORDER BY requested_at DESC LIMIT 1",
        (url,),
    ).fetchone()
    if stopped is not None and stopped["http_status"] in policy.stop_statuses:
        allowed = max(allowed, stopped["requested_at"] + policy.stop_for_s)
    paused = source_state(conn, policy, now).paused_until
    if paused is not None:
        allowed = max(allowed, paused)
    return allowed if allowed > now else None


def refresh_due(
    data_dir: Path,
    transport: httpx.BaseTransport | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> list[RefreshResult]:
    """Refresh every tracked group whose next download is allowed now."""
    conn = connect(database_path(data_dir))
    results: list[RefreshResult] = []
    try:
        catalog = Catalog(conn, data_dir)
        with Downloader(conn, data_dir, transport=transport, sleep=sleep) as downloader:
            for group in catalog.tracked():
                if group not in GROUPS or next_download_at(conn, group) is not None:
                    continue
                try:
                    results.append(refresh_group(catalog, downloader, group))
                except (IngestError, CatalogError) as error:
                    logger.warning("scheduled refresh of %s failed: %s", group, error)
    finally:
        conn.close()
    return results


class Refresher:
    """A background thread that refreshes tracked groups as CelesTrak updates them."""

    def __init__(
        self,
        data_dir: Path,
        transport: httpx.BaseTransport | None = None,
        check_every_s: float = CHECK_EVERY_S,
        first_check_after_s: float = FIRST_CHECK_AFTER_S,
    ) -> None:
        self.data_dir = data_dir
        self.transport = transport
        self.check_every_s = check_every_s
        self.first_check_after_s = first_check_after_s
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="orbital-refresher", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 10.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout)

    def _run(self) -> None:
        wait = self.first_check_after_s
        while not self._stop.wait(wait):
            try:
                for result in refresh_due(self.data_dir, self.transport, self._sleep):
                    logger.info("scheduled refresh: %s", result.message)
            except Exception:  # the scheduler must outlive any one failure
                logger.exception("scheduled refresh failed")
            wait = self.check_every_s

    def _sleep(self, seconds: float) -> None:
        self._stop.wait(seconds)  # pacing between requests, cut short by stop()
