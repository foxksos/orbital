"""The satellite catalog: GP parsing and derived values, snapshots, refreshes, scheduling."""

from __future__ import annotations

import csv
import io
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest

from orbital.catalog.gp import GpError, GpRecord, parse_omm_csv, regime
from orbital.catalog.groups import GROUPS, group_url
from orbital.catalog.refresh import Refresher, next_download_at, refresh_due, refresh_group
from orbital.catalog.store import Catalog, CatalogError, Filters, to_csv
from orbital.ingest import Downloader, Refused
from orbital.storage import open_database

FIXTURE = (Path(__file__).parent / "fixtures" / "celestrak_stations.csv").read_bytes()
HEADER = FIXTURE.decode().splitlines()[0]


def omm_row(
    name: str, norad: int, n: float, e: float, i: float, epoch: str = "2026-12-19T12:00:00.000000"
) -> str:
    """One OMM CSV row in CelesTrak's column order."""
    values = [
        name,
        "2000-001A",
        epoch,
        n,
        e,
        i,
        10.0,
        20.0,
        30.0,
        0,
        "U",
        norad,
        999,
        100,
        0.0001,
        0.0,
        0,
    ]
    out = io.StringIO()
    csv.writer(out, lineterminator="").writerow(values)
    return out.getvalue()


def omm_csv(*rows: str) -> bytes:
    return "\n".join([HEADER, *rows]).encode() + b"\n"


MIXED = omm_csv(
    omm_row("GPS BIIF-1", 36585, 2.00563, 0.0097, 55.0),
    omm_row("GEO COMSAT", 40000, 1.00272, 0.0002, 0.05),
    omm_row("MOLNIYA 1-93", 28163, 2.00610, 0.72, 63.4),
    omm_row("GRAVEYARD SAT", 20000, 0.98000, 0.0010, 5.0),
    omm_row("ISS (ZARYA)", 25544, 15.49923112, 0.0006919, 51.6317),
    omm_row("BROKEN", 99999, 15.0, 1.5, 51.0),
)

# ---------------------------------------------------------------- parsing


def test_parse_a_real_celestrak_download() -> None:
    records = parse_omm_csv(FIXTURE)
    assert len(records) == 17
    iss = records[0]
    assert (iss.norad_id, iss.object_name, iss.object_id) == (25544, "ISS (ZARYA)", "1998-067A")
    assert iss.epoch == "2026-12-19T09:12:58.042368Z"
    assert iss.regime == "LEO"
    # SGP4's Brouwer mean semi-major axis, WGS-72 (6378.135 km): ISS ~413 x 422 km.
    assert iss.perigee_km == pytest.approx(412.76, abs=0.01)
    assert iss.apogee_km == pytest.approx(422.16, abs=0.01)
    assert iss.semimajor_axis_km == pytest.approx(6795.59, abs=0.01)
    assert iss.period_min == pytest.approx(1440 / 15.49923112)
    assert iss.bstar == pytest.approx(0.74167e-4)


def test_regimes_from_mean_elements() -> None:
    by_name = {r.object_name: r for r in parse_omm_csv(MIXED)}
    assert by_name["GPS BIIF-1"].regime == "MEO"
    assert by_name["GPS BIIF-1"].perigee_km == pytest.approx(19_930, abs=30)
    assert by_name["GEO COMSAT"].regime == "GEO"
    assert by_name["MOLNIYA 1-93"].regime == "HEO"
    assert by_name["GRAVEYARD SAT"].regime == "Other"  # circular, above GEO
    assert by_name["ISS (ZARYA)"].regime == "LEO"
    broken = by_name["BROKEN"]  # e > 1: SGP4 rejects it, the elements are still kept
    assert (broken.regime, broken.perigee_km, broken.period_min) == (None, None, 1440 / 15.0)


@pytest.mark.parametrize(
    ("perigee", "apogee", "e", "n", "expected"),
    [
        (400, 420, 0.001, 15.5, "LEO"),
        (1_990, 1_999, 0.0005, 12.5, "LEO"),
        (2_000, 2_100, 0.006, 12.0, "MEO"),
        (35_770, 35_800, 0.0003, 1.0027, "GEO"),
        (35_000, 36_500, 0.02, 1.0, "Other"),  # geosynchronous but not near-circular
        (500, 39_000, 0.74, 2.006, "HEO"),
        (36_100, 36_150, 0.0005, 0.98, "Other"),
    ],
)
def test_regime_rules(perigee: float, apogee: float, e: float, n: float, expected: str) -> None:
    assert regime(perigee, apogee, e, n) == expected


def test_what_is_not_omm_csv_is_refused() -> None:
    with pytest.raises(GpError, match="not OMM CSV"):
        parse_omm_csv(b"No GP data found")
    with pytest.raises(GpError, match="row 2"):
        parse_omm_csv(
            omm_csv("ISS,1998-067A,not-a-date,15.5,0.001,51.6,0,0,0,0,U,25544,999,1,0,0,0")
        )
    assert parse_omm_csv(omm_csv()) == []


def test_large_catalog_numbers_are_kept() -> None:
    (record,) = parse_omm_csv(omm_csv(omm_row("NEW OBJECT", 270_123, 15.2, 0.001, 97.5)))
    assert record.norad_id == 270_123  # beyond TLE's five digits: why ORBITAL reads CSV
    assert record.regime == "LEO"


# ---------------------------------------------------------------- the store


@pytest.fixture
def catalog(tmp_path: Path) -> Catalog:
    return Catalog(open_database(tmp_path), tmp_path)


def _snapshot(
    catalog: Catalog, records: list[GpRecord], sha: str = "a" * 64, at: float = 1.0
) -> int:
    fetch = catalog.conn.execute(
        "INSERT INTO fetches (source, url, requested_at, outcome, sha256, license) "
        "VALUES ('celestrak', 'u', ?, 'downloaded', ?, 'public')",
        (at, sha),
    ).lastrowid
    snapshot = catalog.add_snapshot(
        "stations", fetch_id=int(fetch or 0), url="u", sha256=sha, downloaded_at=at, records=records
    )
    return snapshot.id


def test_filters_sorting_and_paging(catalog: Catalog) -> None:
    snapshot = _snapshot(catalog, parse_omm_csv(MIXED))
    now = parse_omm_csv(MIXED)[0].epoch_unix + 86_400  # one day after the epochs
    names = lambda records: [r.object_name for r in records]  # noqa: E731

    rows, total = catalog.query(snapshot, Filters(regime="LEO"))
    assert (names(rows), total) == (["ISS (ZARYA)"], 1)
    rows, _ = catalog.query(snapshot, Filters(regime="Unknown"))
    assert names(rows) == ["BROKEN"]
    rows, _ = catalog.query(snapshot, Filters(inclination_min=50, inclination_max=56))
    assert names(rows) == ["BROKEN", "GPS BIIF-1", "ISS (ZARYA)"]
    rows, _ = catalog.query(snapshot, Filters(altitude_min_km=30_000))  # perigee above 30,000 km
    assert names(rows) == ["GEO COMSAT", "GRAVEYARD SAT"]
    rows, _ = catalog.query(snapshot, Filters(altitude_max_km=1_000))  # apogee below 1,000 km
    assert names(rows) == ["ISS (ZARYA)"]
    assert catalog.query(snapshot, Filters(max_age_days=2), now=now)[1] == 6
    assert catalog.query(snapshot, Filters(max_age_days=0.5), now=now)[1] == 0
    assert names(catalog.query(snapshot, Filters(q="molniya"))[0]) == ["MOLNIYA 1-93"]
    assert names(catalog.query(snapshot, Filters(q="25544"))[0]) == ["ISS (ZARYA)"]
    assert catalog.query(snapshot, Filters(q="2000-001"))[1] == 6  # designator prefix
    assert catalog.query(snapshot, Filters(q="100%"))[1] == 0  # LIKE wildcards are literal

    rows, _ = catalog.query(snapshot, sort="perigee", descending=True)
    assert names(rows)[0] == "GRAVEYARD SAT"
    assert names(rows)[-1] == "BROKEN"  # unknown heights sort last either way
    rows, _ = catalog.query(snapshot, sort="perigee")
    assert names(rows)[-1] == "BROKEN"
    page, total = catalog.query(snapshot, sort="norad_id", limit=2, offset=2)
    assert ([r.norad_id for r in page], total) == ([28163, 36585], 6)

    assert catalog.regime_counts(snapshot) == {
        "LEO": 1,
        "MEO": 1,
        "GEO": 1,
        "HEO": 1,
        "Other": 1,
        "Unknown": 1,
    }


def test_old_snapshots_are_pruned_with_their_files(catalog: Catalog, tmp_path: Path) -> None:
    records = parse_omm_csv(FIXTURE)
    paths = []
    for n in range(4):
        sha = f"{n}" * 64
        path = tmp_path / "raw" / "celestrak" / f"{sha}.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x")
        paths.append(path)
        _snapshot(catalog, records, sha=sha, at=float(n + 1))
        catalog.conn.execute(
            "UPDATE fetches SET path = ? WHERE sha256 = ?", (f"raw/celestrak/{sha}.txt", sha)
        )
    dropped = catalog.prune("stations", keep=2)
    assert len(dropped) == 2
    assert [s.downloaded_at for s in catalog.snapshots("stations")] == [4.0, 3.0]
    assert [p.exists() for p in paths] == [False, False, True, True]
    assert (
        catalog.conn.execute(
            "SELECT count(*) FROM gp_elements WHERE snapshot_id IN (?, ?)", tuple(dropped)
        ).fetchone()[0]
        == 0
    )
    assert catalog.conn.execute("SELECT count(*) FROM fetches").fetchone()[0] == 4  # the log stays


def test_tracking(catalog: Catalog) -> None:
    catalog.track("stations")
    catalog.track("active")
    catalog.track("stations")
    assert catalog.tracked() == ["active", "stations"]
    catalog.track("active", on=False)
    assert catalog.tracked() == ["stations"]


def test_csv_rows_carry_their_provenance(catalog: Catalog) -> None:
    snapshot_id = _snapshot(catalog, parse_omm_csv(FIXTURE), at=1_800_000_000.0)
    snapshot = catalog.snapshot(snapshot_id)
    assert snapshot is not None
    rows, _ = catalog.query(snapshot_id, Filters(q="ZARYA"))
    table = list(csv.DictReader(io.StringIO(to_csv(snapshot, rows))))
    assert len(table) == 1
    row = table[0]
    assert row["norad_id"] == "25544"
    assert row["perigee_km"] == "412.758"
    assert row["epoch_utc"] == "2026-12-19T09:12:58.042368Z"
    assert row["fetch_id"] == str(snapshot.fetch_id)
    assert row["source_sha256"] == snapshot.sha256
    assert row["downloaded_at_utc"] == "2027-01-15T08:00:00Z"
    assert row["derived_with"].startswith("sgp4 2.27 initialization, WGS-72")


# ---------------------------------------------------------------- refreshing


class CelesTrak:
    """A scripted CelesTrak: each request gets the next queued answer."""

    def __init__(self) -> None:
        self.answers: list[httpx.Response] = []
        self.requests: list[str] = []

    def queue(self, content: bytes, status: int = 200) -> None:
        self.answers.append(
            httpx.Response(status, content=content, headers={"content-type": "text/plain"})
        )

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(str(request.url))
        return self.answers.pop(0)


@pytest.fixture
def celestrak() -> CelesTrak:
    return CelesTrak()


@pytest.fixture
def clock() -> list[float]:
    return [1_800_000_000.0]


@pytest.fixture
def downloader(catalog: Catalog, celestrak: CelesTrak, clock: list[float]) -> Iterator[Downloader]:
    def sleep(seconds: float) -> None:
        clock[0] += seconds

    with Downloader(
        catalog.conn,
        catalog.data_dir,
        transport=httpx.MockTransport(celestrak.handle),
        clock=lambda: clock[0],
        sleep=sleep,
    ) as d:
        yield d


def test_a_refresh_makes_one_snapshot_per_content(
    catalog: Catalog, downloader: Downloader, celestrak: CelesTrak, clock: list[float]
) -> None:
    celestrak.queue(FIXTURE)
    first = refresh_group(catalog, downloader, "stations")
    assert first.created
    assert first.outcome == "downloaded"
    assert first.snapshot.objects == 17
    assert celestrak.requests == [group_url("stations")]
    assert group_url("stations").endswith("GROUP=stations&FORMAT=csv")
    log = catalog.conn.execute(
        "SELECT * FROM fetches WHERE id = ?", (first.snapshot.fetch_id,)
    ).fetchone()
    assert (log["outcome"], log["sha256"]) == ("downloaded", first.snapshot.sha256)

    again = refresh_group(catalog, downloader, "stations")  # within the 2-hour cycle
    assert (again.created, again.outcome, again.snapshot.id) == (False, "cached", first.snapshot.id)
    assert len(celestrak.requests) == 1

    clock[0] += 2 * 3600 + 1
    celestrak.queue(FIXTURE)  # CelesTrak's file had not changed
    same = refresh_group(catalog, downloader, "stations")
    assert (same.created, same.snapshot.id) == (False, first.snapshot.id)

    clock[0] += 2 * 3600 + 1
    celestrak.queue(MIXED)
    new = refresh_group(catalog, downloader, "stations")
    assert new.created
    assert catalog.latest("stations") == new.snapshot


def test_refresh_errors(catalog: Catalog, downloader: Downloader, celestrak: CelesTrak) -> None:
    with pytest.raises(CatalogError, match="unknown CelesTrak group"):
        refresh_group(catalog, downloader, "no-such-group")
    celestrak.queue(b"Invalid query: GROUP")
    with pytest.raises(CatalogError, match="could not be read"):
        refresh_group(catalog, downloader, "stations")
    assert catalog.latest("stations") is None


def test_when_the_next_download_is_allowed(
    catalog: Catalog, downloader: Downloader, celestrak: CelesTrak, clock: list[float]
) -> None:
    conn = catalog.conn
    assert next_download_at(conn, "stations", clock[0]) is None
    celestrak.queue(FIXTURE)
    refresh_group(catalog, downloader, "stations")
    downloaded = conn.execute("SELECT max(requested_at) FROM fetches").fetchone()[0]
    assert next_download_at(conn, "stations", clock[0]) == downloaded + 2 * 3600
    assert next_download_at(conn, "stations", downloaded + 2 * 3600 + 1) is None
    # A 404 for a group: CelesTrak's rules say stop for this URL.
    clock[0] += 3 * 3600
    celestrak.queue(b"Not found", status=404)
    with pytest.raises(Exception, match="404"):
        refresh_group(catalog, downloader, "visual")
    assert next_download_at(conn, "visual", clock[0]) == pytest.approx(clock[0] + 2 * 3600, abs=5)


def test_the_scheduler_refreshes_only_tracked_groups_that_are_due(
    catalog: Catalog, celestrak: CelesTrak, tmp_path: Path
) -> None:
    transport = httpx.MockTransport(celestrak.handle)
    assert refresh_due(tmp_path, transport, sleep=lambda _s: None) == []  # nothing tracked
    catalog.track("stations")
    celestrak.queue(FIXTURE)
    (result,) = refresh_due(tmp_path, transport, sleep=lambda _s: None)
    assert result.created
    assert refresh_due(tmp_path, transport, sleep=lambda _s: None) == []  # not due for 2 h
    assert len(celestrak.requests) == 1
    outcomes = [r[0] for r in catalog.conn.execute("SELECT outcome FROM fetches")]
    assert outcomes == ["downloaded"]  # no "served locally" entries from the scheduler


def test_the_refresher_thread_runs_and_stops(
    catalog: Catalog, celestrak: CelesTrak, tmp_path: Path
) -> None:
    catalog.track("stations")
    celestrak.queue(FIXTURE)
    refresher = Refresher(
        tmp_path, httpx.MockTransport(celestrak.handle), check_every_s=0.05, first_check_after_s=0
    )
    refresher.start()
    deadline = time.time() + 5
    while catalog.latest("stations") is None and time.time() < deadline:
        time.sleep(0.02)
    refresher.stop()
    assert catalog.latest("stations") is not None
    assert len(celestrak.requests) == 1


def test_groups_come_from_celestraks_index() -> None:
    assert {"active", "stations", "starlink", "gps-ops", "geo"} <= set(GROUPS)
    assert "analyst" not in GROUPS
    with pytest.raises(KeyError):
        group_url("../etc")


def test_a_refused_refresh_says_when_to_retry(
    catalog: Catalog, downloader: Downloader, celestrak: CelesTrak, clock: list[float]
) -> None:
    celestrak.queue(b"busy", status=503)
    with pytest.raises(Exception, match="503"):
        refresh_group(catalog, downloader, "stations")
    with pytest.raises(Refused):
        refresh_group(catalog, downloader, "weather")  # the whole source pauses
    assert next_download_at(catalog.conn, "weather", clock[0]) is not None


def test_a_satellites_newest_element_set(catalog: Catalog) -> None:
    older = _snapshot(catalog, parse_omm_csv(FIXTURE), sha="1" * 64, at=1.0)
    newer = _snapshot(catalog, parse_omm_csv(MIXED), sha="2" * 64, at=2.0)
    found = catalog.element_set(25544)
    assert found is not None
    record, snapshot = found
    assert (record.object_name, snapshot.id) == ("ISS (ZARYA)", newer)
    pinned = catalog.element_set(25544, older)
    assert pinned is not None
    assert pinned[1].id == older
    assert catalog.element_set(36086, newer) is None  # not in that snapshot
    assert catalog.element_set(1) is None
