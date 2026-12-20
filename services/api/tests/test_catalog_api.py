"""The catalog endpoints: groups, refresh, tracking, the satellite table, CSV export."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from test_catalog import FIXTURE, MIXED, CelesTrak

from orbital.main import create_app


@pytest.fixture
def celestrak() -> CelesTrak:
    return CelesTrak()


@pytest.fixture
def api(isolated_data_dir: Path, celestrak: CelesTrak) -> Iterator[TestClient]:
    app = create_app(isolated_data_dir, transport=httpx.MockTransport(celestrak.handle))
    app.state.sleep = lambda _seconds: None
    with TestClient(app) as client:
        yield client


def refresh(api: TestClient, group: str = "stations") -> httpx.Response:
    return api.post(f"/v1/data/groups/{group}/refresh")


def test_groups_before_any_download(api: TestClient) -> None:
    body = api.get("/v1/data/groups").json()
    names = [g["name"] for g in body["groups"]]
    assert {"active", "stations", "starlink"} <= set(names)
    stations = next(g for g in body["groups"] if g["name"] == "stations")
    assert stations == {
        "name": "stations",
        "title": "Space stations",
        "section": "Special interest",
        "tracked": False,
        "snapshot": None,
        "next_download_at": None,
    }
    assert body["auto_refresh"] is False  # ORBITAL_AUTO_REFRESH=0 in tests


def test_refresh_then_browse(api: TestClient, celestrak: CelesTrak) -> None:
    celestrak.queue(FIXTURE)
    first = refresh(api)
    assert first.status_code == 200
    assert first.json()["created"] is True
    snapshot = first.json()["snapshot"]
    assert snapshot["objects"] == 17
    assert snapshot["url"].endswith("GROUP=stations&FORMAT=csv")

    again = refresh(api).json()  # within CelesTrak's 2-hour cycle: the local copy
    assert (again["created"], again["outcome"]) == (False, "cached")
    assert len(celestrak.requests) == 1

    group = next(g for g in api.get("/v1/data/groups").json()["groups"] if g["name"] == "stations")
    assert group["snapshot"]["id"] == snapshot["id"]
    assert group["next_download_at"] is not None  # the next update, 2 h after the download

    table = api.get("/v1/data/satellites", params={"group": "stations", "q": "zarya"}).json()
    assert table["total"] == 1
    (iss,) = table["satellites"]
    assert iss["norad_id"] == 25544
    assert iss["regime"] == "LEO"
    assert iss["perigee_km"] == pytest.approx(412.76, abs=0.01)
    assert iss["epoch"].startswith("2026-12-19T09:12:58")
    assert iss["epoch_age_days"] > 0
    assert table["snapshot"]["fetch_id"] == snapshot["fetch_id"]
    assert table["regimes"] == {"LEO": 17}
    assert "WGS-72" in table["model"]

    log = api.get("/v1/fetches").json()["fetches"]
    assert snapshot["fetch_id"] in [f["id"] for f in log]  # every row traces to a download


def test_filters_sorting_paging_and_snapshots(api: TestClient, celestrak: CelesTrak) -> None:
    celestrak.queue(MIXED)
    snapshot = refresh(api, "gnss").json()["snapshot"]
    get = lambda **params: api.get("/v1/data/satellites", params={"group": "gnss", **params})  # noqa: E731
    names = lambda r: [s["object_name"] for s in r.json()["satellites"]]  # noqa: E731
    assert names(get(regime="HEO")) == ["MOLNIYA 1-93"]
    assert names(get(regime="Unknown")) == ["BROKEN"]
    assert names(get(altitude_min_km=30000, sort="perigee", order="desc")) == [
        "GRAVEYARD SAT",
        "GEO COMSAT",
    ]
    assert names(get(inclination_min=60)) == ["MOLNIYA 1-93"]
    page = get(sort="norad_id", limit=2, offset=4).json()
    assert ([s["norad_id"] for s in page["satellites"]], page["total"]) == ([40000, 99999], 6)
    assert get(regime="Polar").status_code == 422
    assert get(sort="mass").status_code == 422
    assert api.get("/v1/data/satellites", params={"snapshot": snapshot["id"]}).json()["total"] == 6
    assert (
        api.get("/v1/data/snapshots", params={"group": "gnss"}).json()["snapshots"][0]["id"]
        == (snapshot["id"])
    )


def test_csv_export_carries_provenance(api: TestClient, celestrak: CelesTrak) -> None:
    celestrak.queue(MIXED)
    snapshot = refresh(api, "gnss").json()["snapshot"]
    response = api.get("/v1/data/satellites.csv", params={"group": "gnss", "regime": "GEO"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"].startswith(
        'attachment; filename="celestrak-gnss-'
    )
    rows = list(csv.DictReader(io.StringIO(response.text)))
    assert [r["object_name"] for r in rows] == ["GEO COMSAT"]
    assert rows[0]["fetch_id"] == str(snapshot["fetch_id"])
    assert rows[0]["source_sha256"] == snapshot["sha256"]
    assert rows[0]["source_url"] == snapshot["url"]


def test_tracking(api: TestClient) -> None:
    response = api.put("/v1/data/groups/starlink/tracking", json={"tracked": True})
    assert response.status_code == 200
    assert response.json()["tracked"] is True
    groups = api.get("/v1/data/groups").json()["groups"]
    assert [g["name"] for g in groups if g["tracked"]] == ["starlink"]
    api.put("/v1/data/groups/starlink/tracking", json={"tracked": False})
    assert not any(g["tracked"] for g in api.get("/v1/data/groups").json()["groups"])


def test_errors(api: TestClient, celestrak: CelesTrak) -> None:
    assert refresh(api, "nonexistent").status_code == 404
    assert refresh(api, "..").status_code in (404, 422)
    missing = api.get("/v1/data/satellites", params={"group": "stations"})
    assert missing.status_code == 404
    assert missing.json()["detail"][0]["type"] == "no_snapshot"
    assert api.get("/v1/data/satellites").status_code == 404  # no group named
    assert api.put("/v1/data/groups/nope/tracking", json={"tracked": True}).status_code == 404

    celestrak.queue(b"busy", status=503)
    failed = refresh(api)
    assert failed.status_code == 502
    assert failed.json()["detail"][0]["type"] == "source_failed"
    paused = refresh(api, "weather")  # CelesTrak asks for a 15-minute pause after a 5xx
    assert paused.status_code == 429
    assert int(paused.headers["retry-after"]) > 0
    group = next(g for g in api.get("/v1/data/groups").json()["groups"] if g["name"] == "weather")
    assert group["next_download_at"] is not None


def test_unreadable_data_is_a_502(api: TestClient, celestrak: CelesTrak) -> None:
    celestrak.queue(b"Invalid query")
    response = refresh(api)
    assert response.status_code == 502
    assert "could not be read" in response.json()["detail"][0]["msg"]


def test_other_sites_cannot_trigger_downloads(api: TestClient, celestrak: CelesTrak) -> None:
    response = api.post(
        "/v1/data/groups/stations/refresh", headers={"sec-fetch-site": "cross-site"}
    )
    assert response.status_code == 403
    assert celestrak.requests == []


def test_the_app_runs_the_refresher_unless_told_not_to(
    isolated_data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ORBITAL_AUTO_REFRESH", "1")
    app = create_app(isolated_data_dir, transport=httpx.MockTransport(CelesTrak().handle))
    with TestClient(app) as client:
        assert app.state.refresher is not None
        assert client.get("/v1/data/groups").json()["auto_refresh"] is True
    assert app.state.refresher._thread is not None
    assert not app.state.refresher._thread.is_alive()  # stopped with the app


def test_the_data_commands(
    isolated_data_dir: Path, celestrak: CelesTrak, capsys: pytest.CaptureFixture[str]
) -> None:
    from orbital.cli import main

    transport = httpx.MockTransport(celestrak.handle)
    assert main(["data", "list", "stations"], transport) == 4  # nothing downloaded yet
    celestrak.queue(FIXTURE)
    assert main(["data", "refresh", "stations"], transport) == 0
    assert "new snapshot" in capsys.readouterr().out
    assert main(["data", "list", "stations", "--sort", "perigee", "--limit", "1"], transport) == 0
    out = capsys.readouterr().out
    assert "17 objects" in out
    assert "SZ-21 MODULE" in out  # the lowest perigee
    out_file = isolated_data_dir.parent / "stations.csv"
    assert main(["data", "export", "stations", "--out", str(out_file)], transport) == 0
    assert out_file.read_text().count("\n") == 18  # header and 17 rows
    assert main(["data", "track", "stations"], transport) == 0
    assert main(["data", "refresh"], transport) == 0  # tracked, but not due for 2 h
    assert "nothing due; stations at" in capsys.readouterr().out
    assert len(celestrak.requests) == 1
    assert main(["data", "groups"], transport) == 0
    assert "* stations" in capsys.readouterr().out
