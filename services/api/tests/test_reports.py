"""Research reports (ADR 0013): made from their own recorded inputs, and from nothing else, so
that a report made again is the same report."""

from __future__ import annotations

import io
import json
import time
import zipfile
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from test_catalog import FIXTURE, CelesTrak

from orbital.cli import main as cli
from orbital.library.store import Library, PaperInput
from orbital.main import create_app
from orbital.reports import bundle as bundles
from orbital.reports.build import build
from orbital.reports.bundle import Bundle, check, read_bundle, to_zip, write_bundle
from orbital.reports.inputs import SPEC, Inputs, ReportError, freeze
from orbital.reports.markdown import escape, fixed, link
from orbital.storage import open_database

AT = "2026-12-19T12:00:00Z"
SATELLITE: dict[str, Any] = {
    "kind": "satellite",
    "norad_id": 25544,
    "at": AT,
    "station": {"lat_deg": 51.4779, "lon_deg": -0.0015, "days": 1},
    "transfer": {"to": 48274},
}
POPULATION: dict[str, Any] = {
    "kind": "population",
    "group": "stations",
    "at": AT,
    "max_age_days": 0.3,
}


@pytest.fixture
def api(isolated_data_dir: Path) -> Iterator[TestClient]:
    celestrak = CelesTrak()
    celestrak.queue(FIXTURE)
    app = create_app(isolated_data_dir, transport=httpx.MockTransport(celestrak.handle))
    app.state.sleep = lambda _seconds: None
    with TestClient(app) as client:
        assert client.post("/v1/data/groups/stations/refresh").status_code == 200
        yield client


def _paper(directory: Path) -> int:
    conn = open_database(directory)
    paper_id = Library(conn, directory).add(
        PaperInput(
            title="Revisiting *Spacetrack* Report #3 <b>",
            source="local",
            authors=["Vallado, D.", "Crawford, P."],
            year=2006,
            doi="10.2514/6.2006-6753",
        )
    )
    Library(conn, directory).update(paper_id, notes="my private remark", tags=["secret-tag"])
    conn.close()
    return paper_id


def _files(response: httpx.Response) -> dict[str, bytes]:
    assert response.status_code == 200, response.text
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        return {n.split("/", 1)[1]: archive.read(n) for n in archive.namelist()}


@pytest.mark.parametrize("spec", [SATELLITE, POPULATION], ids=["satellite", "population"])
def test_a_report_made_again_from_its_inputs_is_identical(
    api: TestClient,
    isolated_data_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    spec: dict[str, Any],
) -> None:
    """The exit criterion of R5: years later, with the catalog and the paper gone."""
    paper_id = _paper(isolated_data_dir)
    response = api.post("/v1/reports", json={**spec, "papers": [paper_id], "notes": "Why.\n\nSo."})
    files = _files(response)
    conn = open_database(isolated_data_dir)
    conn.execute("DELETE FROM gp_snapshots")
    Library(conn, isolated_data_dir).delete(paper_id)
    conn.close()
    much_later = time.time() + 3 * 365 * 86_400
    monkeypatch.setattr(time, "time", lambda: much_later)

    path = isolated_data_dir / "report.zip"
    path.write_bytes(response.content)
    again = build(read_bundle(path).inputs())
    assert again == files
    result = check(read_bundle(path), again)
    assert result.identical
    assert result.software == {}
    assert to_zip(again, "a") == to_zip(files, "a")


def test_a_satellite_report_says_what_the_api_says(api: TestClient) -> None:
    files = _files(api.post("/v1/reports", json=SATELLITE))
    text = files["report.md"].decode()
    base = "/v1/analysis/satellites/25544"
    state = api.get(base + "/state", params={"at": AT}).json()
    assert f"**{state['ground']['height_km']:,.1f} km**" in text
    passes = api.get(
        base + "/passes", params={"lat": 51.4779, "lon": -0.0015, "days": 1, "start": AT}
    ).json()["passes"]
    assert f"**{len(passes)} pass" in text
    assert len(files["data/passes.csv"].splitlines()) == len(passes) + 1
    transfer = api.get(base + "/transfer", params={"to": 48274, "depart": AT}).json()
    assert f"**{transfer['best']['delta_v_ms']:,.1f} m/s**" in text
    # Everything the text points at is in the bundle.
    assert {n for n in files if n.startswith(("figures/", "data/"))} == {
        part.split(")")[0]
        for part in text.split("](")[1:]
        if part.startswith(("figures/", "data/"))
    }
    assert "inputs/report.json" in files
    assert "SHA-256" in text


def test_a_population_report_counts_at_its_own_time(api: TestClient) -> None:
    files = _files(api.post("/v1/reports", json=POPULATION))
    at = datetime.fromisoformat(AT).timestamp()
    inputs = Bundle(files).inputs()
    kept = [r for _, r in inputs.element_sets]
    assert 0 < len(kept) < 17
    assert all(r.epoch_unix >= at - 0.3 * 86_400 for r in kept)
    assert f"**{len(kept)} of 17 objects**" in files["report.md"].decode()
    rows = [line.split(",") for line in files["data/regimes.csv"].decode().splitlines()[1:]]
    assert sum(int(n) for _, n in rows) == len(kept)
    for name in ("inclination", "altitude-low", "altitude-all"):
        lines = files[f"data/{name}.csv"].decode().splitlines()[1:]
        assert sum(int(line.rsplit(",", 1)[1]) for line in lines) == len(kept)


def test_citations_are_escaped_and_carry_nothing_private(
    api: TestClient, isolated_data_dir: Path
) -> None:
    paper_id = _paper(isolated_data_dir)
    files = _files(api.post("/v1/reports", json={**SATELLITE, "papers": [paper_id, paper_id]}))
    text = files["report.md"].decode()
    assert r"1. Vallado, D., Crawford, P. (2006). *Revisiting \*Spacetrack\* Report \#3" in text
    assert "<b>" not in text
    assert "2. Vallado" not in text  # cited twice, listed once
    assert b"@misc{vallado2006revisiting," in files["references.bib"]
    everything = b"".join(files.values())
    assert b"private remark" not in everything
    assert b"secret-tag" not in everything


def test_element_sets_survive_the_file_exactly(api: TestClient, isolated_data_dir: Path) -> None:
    conn = open_database(isolated_data_dir)
    inputs = freeze(SPEC.validate_python({**POPULATION, "max_age_days": None}), conn, Path("."))
    conn.close()
    assert len(inputs.element_sets) == 17
    assert Inputs.parse(inputs.report_json(), inputs.element_sets_csv()) == inputs
    broken = inputs.element_sets_csv().replace("25544", "x", 1)
    with pytest.raises(ReportError, match=r"element-sets\.csv, record"):
        Inputs.parse(inputs.report_json(), broken)
    with pytest.raises(ReportError, match="format"):
        Inputs.parse(inputs.report_json().replace('"format": 1', '"format": 2'), "")


def test_check_names_what_changed(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    files = _files(api.post("/v1/reports", json={"kind": "satellite", "norad_id": 25544}))
    rebuilt = build(Bundle(files).inputs())
    edited = {**files, "report.md": files["report.md"] + b"!", ".DS_Store": b""}
    del edited["data/drift.csv"]
    result = check(Bundle(edited), rebuilt)
    assert not result.identical
    assert (result.changed, result.edited) == (["report.md"], ["report.md"])
    assert (result.missing, result.extra) == (["data/drift.csv"], [".DS_Store"])
    assert check(Bundle({**files, "my-notes.txt": b""}), rebuilt).identical
    now = {**bundles.software(), "numpy": "99"}
    monkeypatch.setattr(bundles, "software", lambda: now)
    assert list(check(Bundle(files), rebuilt).software) == ["numpy"]


def test_the_api_refuses_with_a_reason(api: TestClient) -> None:
    def post(**changes: Any) -> httpx.Response:
        return api.post("/v1/reports", json={**SATELLITE, **changes})

    for changes, words in (
        ({"norad_id": 1}, "no element set for 1"),
        ({"papers": [99]}, "no paper 99"),
        ({"transfer": {"to": 25544}}, "another satellite"),
    ):
        response = post(**changes)
        assert response.status_code == 422
        assert words in response.json()["detail"][0]["msg"]
    assert post(kind="rocket").status_code == 422
    nothing = api.post("/v1/reports", json={**POPULATION, "q": "no such thing"})
    assert "No objects match" in nothing.json()["detail"][0]["msg"]
    foreign = api.post("/v1/reports", json=SATELLITE, headers={"sec-fetch-site": "cross-site"})
    assert foreign.status_code == 403


def test_the_commands(
    api: TestClient, isolated_data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder, zipped = isolated_data_dir / "iss", isolated_data_dir / "iss.zip"
    make = ["report", "satellite", "25544", "--at", "2026-12-19T12:00:00", "--out"]
    assert cli([*make, str(folder)]) == 0
    assert cli([*make, str(folder)]) == 4  # never overwrites
    assert "not an empty folder" in capsys.readouterr().err
    assert cli(["report", "regenerate", str(folder), "--out", str(zipped)]) == 0
    assert read_bundle(zipped).files == read_bundle(folder).files
    assert cli(["report", "check", str(zipped)]) == 0
    assert "identical: 9 files" in capsys.readouterr().out
    (folder / "report.md").write_text("mine")
    assert cli(["report", "check", str(folder)]) == 1
    assert "edited since it was made: report.md" in capsys.readouterr().out
    assert cli([*make, str(isolated_data_dir / "x"), "--lat", "51"]) == 2
    assert cli([*make, str(isolated_data_dir / "x"), "--lat", "91", "--lon", "0"]) == 2
    bad = isolated_data_dir / "bad.zip"
    bad.write_bytes(b"not a zip")
    assert cli(["report", "check", str(bad)]) == 4
    assert cli(["report", "check", str(isolated_data_dir / "absent.zip")]) == 4


def test_a_bundle_is_never_written_over(tmp_path: Path) -> None:
    out = tmp_path / "r.zip"
    write_bundle({"inputs/report.json": b"{}"}, out)
    with pytest.raises(ReportError, match="exists already"):
        write_bundle({}, out)
    with pytest.raises(ReportError, match="element-sets"):
        read_bundle(out).inputs()
    assert json.loads(read_bundle(out).text("inputs/report.json")) == {}


def test_markdown_pieces() -> None:
    assert escape("a|b\n[x](y) & <i>") == r"a\|b \[x\](y) &amp; \<i\>"
    assert link("https://doi.org/10.1/x") == "<https://doi.org/10.1/x>"
    assert link("javascript:alert(1)") == "javascript:alert(1)"
    assert (fixed(-0.0001, 2), fixed(-1.5, 1), fixed(None, 1)) == ("0.00", "-1.5", "")
