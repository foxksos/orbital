"""The data endpoints (sources, download log), storage health, and the orbital command."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from orbital.cli import main
from orbital.main import create_app
from orbital.storage import MIGRATIONS, open_database

STATIONS = "https://celestrak.org/NORAD/elements/gp.php?GROUP=STATIONS&FORMAT=csv"


def _log_rows(directory: Path, rows: list[tuple[str, str, float, str, int | None]]) -> None:
    conn = open_database(directory)
    conn.executemany(
        "INSERT INTO fetches (source, url, requested_at, outcome, http_status, license) "
        "VALUES (?, ?, ?, ?, ?, 'test license')",
        rows,
    )
    conn.close()


# ---------------------------------------------------------------- API


def test_sources_list_their_rules_and_state(client: TestClient) -> None:
    body = client.get("/v1/sources").json()
    by_name = {s["name"]: s for s in body["sources"]}
    assert set(by_name) == {"arxiv", "celestrak", "nasa-iss", "ntrs"}
    celestrak = by_name["celestrak"]
    assert celestrak["hosts"] == ["celestrak.org"]
    assert celestrak["rules"]["fresh_for_s"] == 7200
    assert celestrak["rules"]["stop_statuses"] == [301, 403, 404]
    assert celestrak["rules_url"] == "https://celestrak.org/usage-policy.php"
    assert celestrak["state"] == {
        "status": "ready",
        "last_request_at": None,
        "paused_until": None,
        "paused_reason": None,
        "recent_errors": 0,
    }


def test_a_paused_source_says_so(client: TestClient, isolated_data_dir: Path) -> None:
    import time

    _log_rows(isolated_data_dir, [("celestrak", STATIONS, time.time() - 60, "http_error", 503)])
    celestrak = next(
        s for s in client.get("/v1/sources").json()["sources"] if s["name"] == "celestrak"
    )
    assert celestrak["state"]["status"] == "paused"
    assert "15-minute pause" in celestrak["state"]["paused_reason"]


def test_download_log_newest_first_with_filter(client: TestClient, isolated_data_dir: Path) -> None:
    _log_rows(
        isolated_data_dir,
        [
            ("celestrak", STATIONS, 1_800_000_000.0, "downloaded", 200),
            ("arxiv", "https://export.arxiv.org/api/query?q=x", 1_800_000_010.0, "cached", None),
        ],
    )
    body = client.get("/v1/fetches").json()
    assert body["total"] == 2
    assert [f["source"] for f in body["fetches"]] == ["arxiv", "celestrak"]
    assert body["fetches"][1]["requested_at"] == "2027-01-15T08:00:00Z"
    only = client.get("/v1/fetches", params={"source": "celestrak", "limit": 1}).json()
    assert only["total"] == 1
    assert only["fetches"][0]["license"] == "test license"
    assert client.get("/v1/fetches", params={"limit": 0}).status_code == 422


def test_health_reports_storage(client: TestClient) -> None:
    body = client.get("/health").json()
    assert body["storage"] == {"ok": True, "schema_version": len(MIGRATIONS)}


def test_unusable_storage_degrades_health_but_not_calculations(tmp_path: Path) -> None:
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("a file where the data directory should be")
    with TestClient(create_app(blocker / "data")) as api:
        health = api.get("/health")
        assert health.status_code == 503
        assert health.json()["storage"] == {"ok": False, "schema_version": None}
        assert api.get("/v1/sources").status_code == 503
        assert api.get("/v1/model-card").status_code == 200


# ---------------------------------------------------------------- CLI


def test_cli_db_status(isolated_data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["db", "status"]) == 0
    out = capsys.readouterr().out
    assert str(isolated_data_dir) in out
    assert f"schema version  {len(MIGRATIONS)}" in out


def test_cli_sources(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["ingest", "sources"]) == 0
    out = capsys.readouterr().out
    assert "CelesTrak (celestrak)" in out
    assert "one request per 3 s" in out  # arXiv
    assert "state         ready" in out


def test_cli_fetch_and_log(isolated_data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    transport = httpx.MockTransport(
        lambda _request: httpx.Response(
            200, content=b"OBJECT_NAME\nISS\n", headers={"content-type": "text/csv"}
        )
    )
    assert main(["ingest", "fetch", "celestrak", STATIONS], transport=transport) == 0
    out = capsys.readouterr().out
    assert out.startswith("downloaded: 16 bytes, sha256 ")
    assert str(isolated_data_dir / "raw" / "celestrak") in out
    # Within the 2-hour window the local copy is served, without a request.
    assert main(["ingest", "fetch", "celestrak", STATIONS], transport=transport) == 0
    assert capsys.readouterr().out.startswith("cached: ")
    assert main(["ingest", "log", "--source", "celestrak"]) == 0
    log = capsys.readouterr().out
    assert "celestrak cached" in log
    assert "celestrak downloaded HTTP 200 16 B" in log


def test_cli_exit_codes(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["ingest", "fetch", "celestrak", "https://example.org/x.csv"]) == 3
    assert "refused: CelesTrak URLs must be https on celestrak.org" in capsys.readouterr().err
    failing = httpx.MockTransport(lambda _request: httpx.Response(404, content=b"No GP data"))
    assert main(["ingest", "fetch", "celestrak", STATIONS], transport=failing) == 4
    assert "failed: CelesTrak answered HTTP 404: No GP data" in capsys.readouterr().err
    assert main(["ingest", "fetch", "celestrak", STATIONS], transport=failing) == 3
    assert "allowed again" in capsys.readouterr().err
