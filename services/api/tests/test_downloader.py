"""The download layer enforces each source's published rules (offline, fake clock)."""

from __future__ import annotations

import gzip
import hashlib
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest

from orbital.ingest import (
    POLICIES,
    USER_AGENT,
    DisallowedURL,
    Downloader,
    FetchFailed,
    Refused,
)
from orbital.storage import open_database

CSV = b"OBJECT_NAME,NORAD_CAT_ID\nISS (ZARYA),25544\n"
STATIONS = "https://celestrak.org/NORAD/elements/gp.php?GROUP=STATIONS&FORMAT=csv"
GPS = "https://celestrak.org/NORAD/elements/gp.php?GROUP=GPS-OPS&FORMAT=csv"
ARXIV_A = "https://export.arxiv.org/api/query?search_query=all:hohmann"
ARXIV_B = "https://export.arxiv.org/api/query?search_query=all:lambert"


class Clock:
    def __init__(self) -> None:
        self.now = 1_800_000_000.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


class Server:
    """A scripted HTTP server: a queue of responses, and the requests it saw."""

    def __init__(self) -> None:
        self.responses: list[Callable[[httpx.Request], httpx.Response]] = []
        self.requests: list[httpx.Request] = []

    def reply(self, status: int = 200, content: bytes = CSV, **headers: str) -> None:
        def respond(_request: httpx.Request) -> httpx.Response:
            all_headers = {"content-type": "text/csv; charset=utf-8", **headers}
            return httpx.Response(status, content=content, headers=all_headers)

        self.responses.append(respond)

    def fail(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("connection refused", request=request)

        self.responses.append(respond)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if not self.responses:
            raise AssertionError(f"unexpected request: {request.url}")
        return self.responses.pop(0)(request)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def server() -> Server:
    return Server()


@pytest.fixture
def downloader(tmp_path: Path, clock: Clock, server: Server) -> Iterator[Downloader]:
    conn = open_database(tmp_path)
    with Downloader(
        conn,
        tmp_path,
        transport=httpx.MockTransport(server.handle),
        clock=clock,
        sleep=clock.sleep,
    ) as d:
        yield d


def log(downloader: Downloader) -> list[tuple[str, int | None]]:
    rows = downloader._conn.execute(
        "SELECT outcome, http_status FROM fetches ORDER BY id"
    ).fetchall()
    return [(r[0], r[1]) for r in rows]


# ---------------------------------------------------------------- downloads


def test_download_is_stored_by_checksum_and_logged(
    downloader: Downloader, server: Server, tmp_path: Path
) -> None:
    server.reply(etag='"v1"')
    result = downloader.fetch("celestrak", STATIONS)
    digest = hashlib.sha256(CSV).hexdigest()
    assert result.outcome == "downloaded"
    assert result.sha256 == digest
    assert result.path == tmp_path / "raw" / "celestrak" / f"{digest}.csv"
    assert result.read_bytes() == CSV
    row = downloader._conn.execute("SELECT * FROM fetches").fetchone()
    assert row["source"] == "celestrak"
    assert row["url"] == STATIONS
    assert row["http_status"] == 200
    assert row["bytes"] == len(CSV)
    assert row["etag"] == '"v1"'
    assert row["license"] == POLICIES["celestrak"].license
    assert not list(tmp_path.rglob("*.part"))


def test_requests_identify_the_software_and_accept_gzip(
    downloader: Downloader, server: Server
) -> None:
    server.reply(content=gzip.compress(CSV), **{"content-encoding": "gzip"})
    result = downloader.fetch("celestrak", STATIONS)
    request = server.requests[0]
    assert request.headers["user-agent"] == USER_AGENT
    assert "gzip" in request.headers["accept-encoding"]
    assert result.read_bytes() == CSV  # stored decompressed


@pytest.mark.parametrize(
    "url",
    [
        "http://celestrak.org/NORAD/elements/gp.php?GROUP=STATIONS",  # not https
        "https://celestrak.com/NORAD/elements/gp.php?GROUP=STATIONS",  # another host
        "https://example.org/data.csv",
    ],
)
def test_urls_outside_the_source_are_refused_before_anything_happens(
    downloader: Downloader, server: Server, url: str
) -> None:
    with pytest.raises(DisallowedURL):
        downloader.fetch("celestrak", url)
    assert server.requests == []
    assert log(downloader) == []


def test_unknown_sources_are_refused(downloader: Downloader) -> None:
    with pytest.raises(Exception, match="unknown source 'spacetrack'"):
        downloader.fetch("spacetrack", STATIONS)


# ---------------------------------------------------------------- freshness


def test_a_fresh_copy_is_served_without_a_request(
    downloader: Downloader, server: Server, clock: Clock
) -> None:
    """CelesTrak: one download per 2-hour update."""
    server.reply()
    first = downloader.fetch("celestrak", STATIONS)
    clock.now += 2 * 3600 - 1
    again = downloader.fetch("celestrak", STATIONS)
    assert again.outcome == "cached"
    assert again.path == first.path
    assert len(server.requests) == 1
    assert log(downloader) == [("downloaded", 200), ("cached", None)]


def test_after_the_window_the_request_is_conditional(
    downloader: Downloader, server: Server, clock: Clock
) -> None:
    server.reply(etag='"v1"', **{"last-modified": "Sun, 20 Dec 2026 00:00:00 GMT"})
    first = downloader.fetch("celestrak", STATIONS)
    clock.now += 2 * 3600 + 1
    server.reply(status=304, content=b"")
    again = downloader.fetch("celestrak", STATIONS)
    request = server.requests[1]
    assert request.headers["if-none-match"] == '"v1"'
    assert request.headers["if-modified-since"] == "Sun, 20 Dec 2026 00:00:00 GMT"
    assert again.outcome == "not_modified"
    assert again.path == first.path
    assert again.sha256 == first.sha256


def test_a_missing_local_copy_is_downloaded_again(downloader: Downloader, server: Server) -> None:
    server.reply()
    first = downloader.fetch("celestrak", STATIONS)
    first.path.unlink()
    server.reply()
    again = downloader.fetch("celestrak", STATIONS)
    assert again.outcome == "downloaded"
    assert "if-none-match" not in server.requests[1].headers
    assert again.path.exists()


# ---------------------------------------------------------------- pacing


def test_arxiv_requests_are_three_seconds_apart(
    downloader: Downloader, server: Server, clock: Clock
) -> None:
    server.reply(content=b"<feed/>", **{"content-type": "application/atom+xml"})
    server.reply(content=b"<feed/>", **{"content-type": "application/atom+xml"})
    downloader.fetch("arxiv", ARXIV_A)
    clock.now += 0.5
    downloader.fetch("arxiv", ARXIV_B)
    assert clock.slept == [pytest.approx(2.5)]


def test_sources_are_paced_independently(
    downloader: Downloader, server: Server, clock: Clock
) -> None:
    server.reply(content=b"<feed/>")
    server.reply()
    downloader.fetch("arxiv", ARXIV_A)
    downloader.fetch("celestrak", STATIONS)
    assert clock.slept == []


# ---------------------------------------------------------------- errors


def test_a_403_is_not_retried_for_two_hours(
    downloader: Downloader, server: Server, clock: Clock
) -> None:
    """CelesTrak: on 301/403/404, stop; repeating will not change the result."""
    server.reply(status=403, content=b"Data is updated once every 2 hours.")
    with pytest.raises(FetchFailed, match="HTTP 403: Data is updated once every 2 hours"):
        downloader.fetch("celestrak", STATIONS)
    clock.now += 3600
    with pytest.raises(Refused) as refused:
        downloader.fetch("celestrak", STATIONS)
    assert refused.value.retry_at == pytest.approx(clock.now + 3600)
    assert len(server.requests) == 1
    # Other URLs of the source are not affected by this URL's stop.
    server.reply()
    assert downloader.fetch("celestrak", GPS).outcome == "downloaded"
    clock.now += 3601
    server.reply()
    assert downloader.fetch("celestrak", STATIONS).outcome == "downloaded"
    assert log(downloader) == [
        ("http_error", 403),
        ("refused", None),
        ("downloaded", 200),
        ("downloaded", 200),
    ]


def test_redirects_are_reported_not_followed(downloader: Downloader, server: Server) -> None:
    server.reply(status=301, content=b"", location="https://celestrak.org/elsewhere")
    with pytest.raises(FetchFailed) as failed:
        downloader.fetch("celestrak", STATIONS)
    assert failed.value.http_status == 301
    assert len(server.requests) == 1


NTRS_PDF = "https://ntrs.nasa.gov/api/citations/19650002270/downloads/19650002270.pdf"
S3 = "https://sti-public.s3.us-gov-west-1.amazonaws.com/19650002270/19650002270.pdf"


def test_ntrs_follows_one_redirect_to_its_s3_bucket(downloader: Downloader, server: Server) -> None:
    signed = f"{S3}?AWSAccessKeyId=EXAMPLE&Expires=1&Signature=SECRET"
    server.reply(status=302, content=b"Found", location=signed)
    server.reply(content=b"%PDF-1.4 fake", **{"content-type": "application/pdf"})
    result = downloader.fetch("ntrs", NTRS_PDF)
    assert result.outcome == "downloaded"
    assert result.path.suffix == ".pdf"
    assert [str(r.url) for r in server.requests] == [NTRS_PDF, signed]
    row = downloader._conn.execute("SELECT url, detail FROM fetches").fetchone()
    assert row["url"] == NTRS_PDF
    assert row["detail"] == "served from sti-public.s3.us-gov-west-1.amazonaws.com"
    dump = "".join(str(tuple(r)) for r in downloader._conn.execute("SELECT * FROM fetches"))
    assert "Signature" not in dump


def test_redirects_elsewhere_are_errors_without_echoing_the_target(
    downloader: Downloader, server: Server
) -> None:
    server.reply(status=302, content=b"", location="https://evil.example/x?token=SECRET")
    with pytest.raises(FetchFailed, match=r"HTTP 302: redirect to evil\.example"):
        downloader.fetch("ntrs", NTRS_PDF)
    assert len(server.requests) == 1
    dump = "".join(str(tuple(r)) for r in downloader._conn.execute("SELECT * FROM fetches"))
    assert "SECRET" not in dump


def test_only_one_redirect_hop_is_followed(downloader: Downloader, server: Server) -> None:
    server.reply(status=302, content=b"", location=S3)
    server.reply(status=302, content=b"", location=f"{S3}?again=1")
    with pytest.raises(FetchFailed, match="HTTP 302"):
        downloader.fetch("ntrs", NTRS_PDF)
    assert len(server.requests) == 2
    detail = downloader._conn.execute("SELECT detail FROM fetches").fetchone()[0]
    assert detail.startswith("served from sti-public")


def test_a_server_error_pauses_the_whole_source(
    downloader: Downloader, server: Server, clock: Clock
) -> None:
    """CelesTrak: on 500/503, all requests stop for at least 15 minutes."""
    server.reply(status=503, content=b"busy")
    with pytest.raises(FetchFailed):
        downloader.fetch("celestrak", STATIONS)
    clock.now += 14 * 60
    with pytest.raises(Refused, match="15-minute pause"):
        downloader.fetch("celestrak", GPS)
    state = downloader.state("celestrak")
    assert state.paused_until == pytest.approx(clock.now + 60)
    clock.now += 61
    server.reply()
    assert downloader.fetch("celestrak", GPS).outcome == "downloaded"


def test_too_many_errors_pause_the_source(
    downloader: Downloader, server: Server, clock: Clock
) -> None:
    """ORBITAL stops at 10 errors in 2 hours, well before CelesTrak's firewall at 50."""
    for n in range(10):
        server.reply(status=404, content=b"no such group")
        with pytest.raises(FetchFailed):
            downloader.fetch("celestrak", f"{GPS}&n={n}")
        clock.now += 60
    with pytest.raises(Refused, match="10 HTTP errors in 2 h"):
        downloader.fetch("celestrak", STATIONS)
    assert len(server.requests) == 10
    assert downloader.state("celestrak").recent_errors == 10


def test_network_errors_are_logged(downloader: Downloader, server: Server) -> None:
    server.fail()
    with pytest.raises(FetchFailed, match="network error"):
        downloader.fetch("ntrs", "https://ntrs.nasa.gov/api/citations/search?q=hohmann")
    assert log(downloader) == [("network_error", None)]


def test_rules_hold_across_restarts(tmp_path: Path, clock: Clock, server: Server) -> None:
    """The rules are read from the download log, not kept in memory."""
    transport = httpx.MockTransport(server.handle)
    server.reply(status=503, content=b"busy")
    first = Downloader(open_database(tmp_path), tmp_path, transport=transport, clock=clock)
    with first, pytest.raises(FetchFailed):
        first.fetch("celestrak", STATIONS)
    second = Downloader(open_database(tmp_path), tmp_path, transport=transport, clock=clock)
    with second, pytest.raises(Refused):
        second.fetch("celestrak", STATIONS)
    assert len(server.requests) == 1


# ---------------------------------------------------------------- policies


def test_policies_match_the_published_rules() -> None:
    arxiv, celestrak = POLICIES["arxiv"], POLICIES["celestrak"]
    assert arxiv.min_interval_s == 3.0
    assert arxiv.fresh_for_s == 86400
    assert celestrak.fresh_for_s == 7200
    assert celestrak.stop_statuses == {301, 403, 404}
    assert celestrak.server_error_pause_s == 900
    assert celestrak.max_errors < 50
    for policy in POLICIES.values():
        assert policy.rules_url.startswith("https://")
        assert policy.license
        assert policy.citation
