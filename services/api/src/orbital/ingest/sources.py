"""The public sources ORBITAL downloads from, and the rules each one publishes.

Each ``SourcePolicy`` encodes a source's published usage rules, read on
2026-12-20 from the page in ``rules_url``. Where a source states no limit,
ORBITAL picks a polite one and says so in ``notes``. The ``Downloader``
enforces every policy, so ingestion code cannot break a rule by accident.
Changing a value here means re-reading the source's rules.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

HOUR: Final = 3600.0
DAY: Final = 86400.0


@dataclass(frozen=True)
class SourcePolicy:
    name: str
    title: str
    provides: str
    #: Hosts ORBITAL may request from this source (HTTPS only).
    hosts: frozenset[str]
    #: Least time between two requests to the source (any URL).
    min_interval_s: float
    #: A URL fetched less than this long ago is served from the local copy.
    fresh_for_s: float
    #: HTTP statuses the source says not to retry; such a URL waits ``stop_for_s``.
    stop_statuses: frozenset[int]
    stop_for_s: float
    #: After an HTTP 5xx the whole source pauses this long.
    server_error_pause_s: float
    #: More HTTP errors than this in ``error_window_s`` pause the source.
    max_errors: int
    error_window_s: float
    license: str
    citation: str
    rules_url: str
    notes: str
    #: Hosts a redirect may lead to (one hop, HTTPS). Empty: redirects are errors.
    redirect_hosts: frozenset[str] = frozenset()


ARXIV: Final = SourcePolicy(
    name="arxiv",
    title="arXiv",
    provides="Metadata of scientific papers (and the PDFs, for personal research use).",
    hosts=frozenset({"export.arxiv.org", "arxiv.org"}),
    # "make no more than one request every three seconds, and limit requests
    # to a single connection at a time."
    min_interval_s=3.0,
    # "there is no need to call the API more than once in a day for the same query."
    fresh_for_s=DAY,
    stop_statuses=frozenset({403}),
    stop_for_s=DAY,
    server_error_pause_s=10 * 60,
    max_errors=10,
    error_window_s=HOUR,
    license=(
        "Metadata: CC0 1.0 (public domain). E-prints: copyright of their authors; kept for "
        "personal research use, never served or redistributed."
    ),
    citation="arXiv.org (metadata under CC0 1.0)",
    rules_url="https://info.arxiv.org/help/api/tou.html",
    notes="Single connection at a time. Link to the arXiv abstract page when sharing a paper.",
)

CELESTRAK: Final = SourcePolicy(
    name="celestrak",
    title="CelesTrak",
    provides="General perturbations (GP) orbital data for cataloged satellites, as OMM.",
    hosts=frozenset({"celestrak.org"}),
    # No per-request interval is published; one request every 2 s is ORBITAL's choice.
    min_interval_s=2.0,
    # "updates are once every 2 hours" and "only download data once per update"
    # (enforced by CelesTrak with HTTP 403 since 2026-03-26).
    fresh_for_s=2 * HOUR,
    # HTTP 301, 403 or 404: "stop and report"; repeating will not change the result.
    stop_statuses=frozenset({301, 403, 404}),
    stop_for_s=2 * HOUR,
    # HTTP 500 or 503: "All requests should stop for at least 15 minutes."
    server_error_pause_s=15 * 60,
    # CelesTrak firewalls an address after 50 such errors in 2 hours; ORBITAL stops at 10.
    max_errors=10,
    error_window_s=2 * HOUR,
    license="Public data; follow the CelesTrak usage policy and credit CelesTrak.",
    citation="CelesTrak (celestrak.org)",
    rules_url="https://celestrak.org/usage-policy.php",
    notes=(
        "Request FORMAT=csv (OMM; JSON is about 3 times larger). TLE cannot represent catalog "
        "numbers above 99999. GP data is meant for the SGP4 propagator."
    ),
)

NTRS: Final = SourcePolicy(
    name="ntrs",
    title="NASA Technical Reports Server",
    provides="Metadata and full texts of NASA technical reports and papers.",
    hosts=frozenset({"ntrs.nasa.gov"}),
    # No rate limit is published; one request a second is ORBITAL's choice.
    min_interval_s=1.0,
    fresh_for_s=DAY,
    stop_statuses=frozenset({403}),
    stop_for_s=DAY,
    server_error_pause_s=5 * 60,
    max_errors=10,
    error_window_s=HOUR,
    license=(
        "Not protected by copyright unless noted in each record's metadata; some documents "
        "belong to private parties and need their owner's permission to reuse."
    ),
    citation="NASA STI Compliance and Distribution Services",
    rules_url="https://sti.nasa.gov/disclaimers/",
    notes="Acknowledge NASA as the source. Bulk metadata is also published as yearly ndjson files.",
    # Download links answer 302 to a pre-signed URL on NASA STI's public S3 bucket.
    redirect_hosts=frozenset({"sti-public.s3.us-gov-west-1.amazonaws.com"}),
)

NASA_ISS: Final = SourcePolicy(
    name="nasa-iss",
    title="NASA ISS trajectory data",
    provides=(
        "The ISS's predicted trajectory from NASA's Trajectory Operations and Planning: "
        "CCSDS OEM state vectors in J2000, used to check SGP4."
    ),
    hosts=frozenset({"nasa-public-data.s3.amazonaws.com"}),
    # No rate limit is published; one request a second is ORBITAL's choice.
    min_interval_s=1.0,
    # The file is republished every few days; once a day is plenty.
    fresh_for_s=DAY,
    stop_statuses=frozenset({403, 404}),
    stop_for_s=DAY,
    server_error_pause_s=10 * 60,
    max_errors=5,
    error_window_s=HOUR,
    license="U.S. Government work: public domain in the United States (data.nasa.gov: us-pd).",
    citation="NASA Johnson Space Center, Trajectory Operations and Planning (ISS OEM)",
    rules_url="https://www.nasa.gov/general/spaceflight-nasa-gov-has-been-retired/",
    notes="State vectors every 4 minutes for about two weeks, with planned maneuvers.",
)

POLICIES: Final[dict[str, SourcePolicy]] = {p.name: p for p in (ARXIV, CELESTRAK, NTRS, NASA_ISS)}
