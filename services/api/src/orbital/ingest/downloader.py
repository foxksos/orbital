"""Downloads from public sources, within each source's published rules.

``Downloader.fetch(source, url)`` is the only way ORBITAL reaches a public
source. Before any request it checks, in order:

1. the URL is HTTPS on one of the source's hosts;
2. a copy fetched within the source's freshness window is served locally
   (no request);
3. the URL is not waiting after a status the source says not to retry;
4. the source is not paused after a server error or too many errors;
5. the minimum interval since the source's last request has passed (it
   waits for it).

Redirects are reported as errors, not followed, except one hop over HTTPS to
a host the source's policy names (``redirect_hosts``: NTRS serves its files
from pre-signed URLs on its storage bucket). The signed URL is never logged.

Every outcome, the local copies served included, is one row in the
``fetches`` table: the download log, with source, URL, time, HTTP status,
size, SHA-256 and license. The rules are read back from that log, so they
hold across restarts. Requests are sequential (one connection at a time).
Files are stored once per content checksum under ``raw/<source>/``.
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
import threading
import time
from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final
from urllib.parse import urlsplit

import httpx

from orbital import __version__
from orbital.ingest.sources import POLICIES, SourcePolicy

#: Identifies the software, never the person running it.
USER_AGENT: Final = f"ORBITAL/{__version__} (aerospace research platform; local use)"

#: Outcomes that are a request to the source (the others are local).
NETWORK_OUTCOMES: Final = ("downloaded", "not_modified", "http_error", "network_error")

_REDIRECTS: Final = frozenset({301, 302, 303, 307, 308})

#: One request at a time per source in this process (arXiv: "a single
#: connection at a time"), also when API worker threads fetch concurrently.
_SOURCE_LOCKS: Final[defaultdict[str, threading.Lock]] = defaultdict(threading.Lock)

_EXTENSIONS: Final = {
    "text/csv": ".csv",
    "application/json": ".json",
    "application/pdf": ".pdf",
    "application/atom+xml": ".xml",
    "application/xml": ".xml",
    "text/xml": ".xml",
    "text/plain": ".txt",
}


class IngestError(Exception):
    """Base class: a fetch that produced no data."""


class DisallowedURL(IngestError):  # noqa: N818 - reads as a sentence: raise DisallowedURL
    """The URL is not HTTPS on one of the source's hosts (nothing was logged or sent)."""


class Refused(IngestError):  # noqa: N818
    """The source's rules forbid a request now; ``retry_at`` says when they allow one."""

    def __init__(self, message: str, retry_at: float) -> None:
        super().__init__(message)
        self.retry_at = retry_at


class FetchFailed(IngestError):  # noqa: N818
    """The request was sent and failed (HTTP error or network error)."""

    def __init__(self, message: str, http_status: int | None = None) -> None:
        super().__init__(message)
        self.http_status = http_status


@dataclass(frozen=True)
class FetchResult:
    fetch_id: int
    source: str
    url: str
    outcome: str  # downloaded, not_modified or cached
    path: Path
    sha256: str
    size: int
    content_type: str | None

    def read_bytes(self) -> bytes:
        return self.path.read_bytes()


@dataclass(frozen=True)
class SourceState:
    """What the rules currently allow for a source (derived from the download log)."""

    last_request_at: float | None
    paused_until: float | None
    paused_reason: str | None
    recent_errors: int


def source_state(conn: sqlite3.Connection, policy: SourcePolicy, now: float) -> SourceState:
    """What a source's rules allow at ``now``, read from the download log."""
    placeholders = ", ".join("?" for _ in NETWORK_OUTCOMES)
    last = conn.execute(
        f"SELECT max(requested_at) FROM fetches WHERE source = ? AND outcome IN ({placeholders})",
        (policy.name, *NETWORK_OUTCOMES),
    ).fetchone()[0]
    server_error = conn.execute(
        "SELECT requested_at, http_status FROM fetches WHERE source = ? AND outcome = "
        "'http_error' AND http_status >= 500 ORDER BY requested_at DESC LIMIT 1",
        (policy.name,),
    ).fetchone()
    errors = conn.execute(
        "SELECT count(*), min(requested_at) FROM fetches WHERE source = ? AND outcome = "
        "'http_error' AND requested_at > ?",
        (policy.name, now - policy.error_window_s),
    ).fetchone()
    paused_until: float | None = None
    reason: str | None = None
    if server_error is not None:
        until = server_error["requested_at"] + policy.server_error_pause_s
        if now < until:
            paused_until = until
            reason = (
                f"HTTP {server_error['http_status']}; its rules ask for a "
                f"{policy.server_error_pause_s / 60:g}-minute pause"
            )
    if errors[0] >= policy.max_errors:
        until = errors[1] + policy.error_window_s
        if paused_until is None or until > paused_until:
            paused_until = until
            reason = (
                f"{errors[0]} HTTP errors in {policy.error_window_s / 3600:g} h "
                f"(ORBITAL stops at {policy.max_errors})"
            )
    return SourceState(
        last_request_at=last,
        paused_until=paused_until,
        paused_reason=reason,
        recent_errors=int(errors[0]),
    )


class Downloader:
    def __init__(
        self,
        conn: sqlite3.Connection,
        data_dir: Path,
        *,
        policies: Mapping[str, SourcePolicy] = POLICIES,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
        timeout_s: float = 60.0,
    ) -> None:
        self._conn = conn
        self._data_dir = data_dir
        self._policies = policies
        self._clock = clock
        self._sleep = sleep
        self._client = httpx.Client(
            transport=transport,
            timeout=timeout_s,
            follow_redirects=False,  # a redirect is reported, not followed (CelesTrak: stop on 301)
            headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"},
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> Downloader:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    # ------------------------------------------------------------ public

    def policy(self, source: str) -> SourcePolicy:
        try:
            return self._policies[source]
        except KeyError:
            known = ", ".join(sorted(self._policies))
            raise IngestError(f"unknown source {source!r} (known: {known})") from None

    def state(self, source: str) -> SourceState:
        policy = self.policy(source)
        return self._source_state(policy, self._clock())

    def fetch(self, source: str, url: str) -> FetchResult:
        policy = self.policy(source)
        self._check_url(policy, url)
        with _SOURCE_LOCKS[policy.name]:
            return self._fetch(policy, url)

    def _fetch(self, policy: SourcePolicy, url: str) -> FetchResult:
        now = self._clock()

        fresh = self._latest_copy(url, since=now - policy.fresh_for_s)
        if fresh is not None and (self._data_dir / fresh["path"]).exists():
            fetch_id = self._log(
                policy,
                url,
                now,
                "cached",
                sha256=fresh["sha256"],
                size=fresh["bytes"],
                content_type=fresh["content_type"],
                path=fresh["path"],
                detail=f"fetched less than {policy.fresh_for_s / 3600:g} h ago",
            )
            return self._result(fetch_id, policy, url, "cached", fresh)

        self._check_allowed(policy, url, now)
        last = self._source_state(policy, now).last_request_at
        if last is not None and now - last < policy.min_interval_s:
            self._sleep(policy.min_interval_s - (now - last))
            now = self._clock()

        previous = self._latest_copy(url, since=None)
        headers = {}
        if previous is not None and (self._data_dir / previous["path"]).exists():
            if previous["etag"]:
                headers["If-None-Match"] = previous["etag"]
            if previous["last_modified"]:
                headers["If-Modified-Since"] = previous["last_modified"]

        via: str | None = None
        try:
            response = self._client.get(url, headers=headers)
            target = self._allowed_redirect(policy, response)
            if target is not None:
                # One hop, to a host the source's policy names (NTRS serves its
                # files from pre-signed S3 URLs). The signed URL is not logged.
                via = urlsplit(target).hostname
                response = self._client.get(target)
        except httpx.TransportError as error:
            self._log(policy, url, now, "network_error", detail=type(error).__name__)
            raise FetchFailed(f"{policy.title}: network error ({type(error).__name__})") from error
        served_from = f"served from {via}" if via else None

        if response.status_code == 304 and previous is not None:
            fetch_id = self._log(
                policy,
                url,
                now,
                "not_modified",
                status=304,
                sha256=previous["sha256"],
                size=previous["bytes"],
                content_type=previous["content_type"],
                path=previous["path"],
                etag=previous["etag"],
                last_modified=previous["last_modified"],
            )
            return self._result(fetch_id, policy, url, "not_modified", previous)

        if response.status_code != 200:
            snippet = " ".join(response.text[:300].split())
            if response.status_code in _REDIRECTS:
                # Never echo a redirect target: it may carry a signature.
                snippet = f"redirect to {urlsplit(response.headers.get('location', '')).hostname}"
            detail = "; ".join(part for part in (served_from, snippet) if part) or None
            self._log(policy, url, now, "http_error", status=response.status_code, detail=detail)
            raise FetchFailed(
                f"{policy.title} answered HTTP {response.status_code}"
                + (f": {snippet}" if snippet else ""),
                response.status_code,
            )

        content = response.content
        digest = hashlib.sha256(content).hexdigest()
        content_type = response.headers.get("content-type", "").split(";")[0].strip() or None
        relative = self._store(policy, digest, content, content_type)
        fetch_id = self._log(
            policy,
            url,
            now,
            "downloaded",
            status=200,
            sha256=digest,
            size=len(content),
            content_type=content_type,
            path=relative,
            etag=None if via else response.headers.get("etag"),
            last_modified=None if via else response.headers.get("last-modified"),
            detail=served_from,
        )
        return FetchResult(
            fetch_id=fetch_id,
            source=policy.name,
            url=url,
            outcome="downloaded",
            path=self._data_dir / relative,
            sha256=digest,
            size=len(content),
            content_type=content_type,
        )

    # ------------------------------------------------------------ rules

    @staticmethod
    def _allowed_redirect(policy: SourcePolicy, response: httpx.Response) -> str | None:
        if response.status_code not in _REDIRECTS or not policy.redirect_hosts:
            return None
        target = str(response.headers.get("location", ""))
        parts = urlsplit(target)
        if parts.scheme == "https" and parts.hostname in policy.redirect_hosts:
            return target
        return None

    @staticmethod
    def _check_url(policy: SourcePolicy, url: str) -> None:
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.hostname not in policy.hosts:
            hosts = ", ".join(sorted(policy.hosts))
            raise DisallowedURL(f"{policy.title} URLs must be https on {hosts}: {url}")

    def _check_allowed(self, policy: SourcePolicy, url: str, now: float) -> None:
        stopped = self._conn.execute(
            "SELECT requested_at, http_status FROM fetches WHERE url = ? AND outcome = "
            "'http_error' ORDER BY requested_at DESC LIMIT 1",
            (url,),
        ).fetchone()
        if stopped is not None and stopped["http_status"] in policy.stop_statuses:
            retry_at = stopped["requested_at"] + policy.stop_for_s
            if now < retry_at:
                reason = (
                    f"{policy.title} answered HTTP {stopped['http_status']} for this URL, which "
                    f"its rules say not to retry; ORBITAL waits {policy.stop_for_s / 3600:g} h"
                )
                self._log(policy, url, now, "refused", detail=reason)
                raise Refused(reason, retry_at)
        state = self._source_state(policy, now)
        if state.paused_until is not None:
            reason = f"{policy.title} is paused: {state.paused_reason}"
            self._log(policy, url, now, "refused", detail=reason)
            raise Refused(reason, state.paused_until)

    def _source_state(self, policy: SourcePolicy, now: float) -> SourceState:
        return source_state(self._conn, policy, now)

    # ------------------------------------------------------------ storage

    def _latest_copy(self, url: str, since: float | None) -> sqlite3.Row | None:
        query = (
            "SELECT * FROM fetches WHERE url = ? AND outcome IN ('downloaded', 'not_modified') "
            "AND path IS NOT NULL"
        )
        params: tuple[object, ...] = (url,)
        if since is not None:
            query += " AND requested_at > ?"
            params = (url, since)
        row: sqlite3.Row | None = self._conn.execute(
            query + " ORDER BY requested_at DESC LIMIT 1", params
        ).fetchone()
        return row

    def _store(
        self, policy: SourcePolicy, digest: str, content: bytes, content_type: str | None
    ) -> str:
        extension = _EXTENSIONS.get(content_type or "", ".bin")
        relative = Path("raw") / policy.name / f"{digest}{extension}"
        target = self._data_dir / relative
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            partial = target.with_suffix(target.suffix + ".part")
            partial.write_bytes(content)
            os.replace(partial, target)  # atomic: never a half-written file under its name
        return relative.as_posix()

    def _log(
        self,
        policy: SourcePolicy,
        url: str,
        at: float,
        outcome: str,
        *,
        status: int | None = None,
        sha256: str | None = None,
        size: int | None = None,
        content_type: str | None = None,
        path: str | None = None,
        etag: str | None = None,
        last_modified: str | None = None,
        detail: str | None = None,
    ) -> int:
        cursor = self._conn.execute(
            "INSERT INTO fetches (source, url, requested_at, outcome, http_status, bytes, sha256, "
            "content_type, path, etag, last_modified, license, detail) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                policy.name,
                url,
                at,
                outcome,
                status,
                size,
                sha256,
                content_type,
                path,
                etag,
                last_modified,
                policy.license,
                detail,
            ),
        )
        assert cursor.lastrowid is not None
        return cursor.lastrowid

    def _result(
        self, fetch_id: int, policy: SourcePolicy, url: str, outcome: str, row: sqlite3.Row
    ) -> FetchResult:
        return FetchResult(
            fetch_id=fetch_id,
            source=policy.name,
            url=url,
            outcome=outcome,
            path=self._data_dir / row["path"],
            sha256=row["sha256"],
            size=row["bytes"],
            content_type=row["content_type"],
        )
