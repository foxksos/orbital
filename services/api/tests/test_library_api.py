"""The library endpoints: search, edit, PDFs, BibTeX, uploads, arXiv and NTRS."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from pdf_factory import make_pdf, paper_pages
from test_library_import import ARXIV_FEED, NTRS_CITATION, NTRS_SEARCH, Routes

from orbital.main import create_app


@pytest.fixture
def routes() -> Routes:
    return Routes()


@pytest.fixture
def api(isolated_data_dir: Path, routes: Routes) -> Iterator[TestClient]:
    app = create_app(isolated_data_dir, transport=httpx.MockTransport(routes.handle))
    app.state.sleep = lambda _seconds: None
    with TestClient(app) as client:
        yield client


def upload(api: TestClient, path: Path, name: str | None = None) -> httpx.Response:
    return api.post(
        "/v1/library/import/pdf",
        params={"filename": name or path.name},
        content=path.read_bytes(),
        headers={"content-type": "application/pdf"},
    )


@pytest.fixture
def paper(api: TestClient, tmp_path: Path) -> int:
    pdf = make_pdf(
        tmp_path / "transfer.pdf",
        paper_pages("Optimal Transfers Between Circular Orbits"),
        {
            "/Author": "Ada Lovelace",
            "/CreationDate": "D:20240101000000Z",
            "/Creator": "LaTeX with hyperref",
        },
    )
    response = upload(api, pdf)
    assert response.status_code == 201, response.text
    paper_id: int = response.json()["paper_id"]
    return paper_id


def test_upload_search_and_detail(api: TestClient, paper: int) -> None:
    body = api.get("/v1/library/papers", params={"q": '"hohmann transfer"'}).json()
    assert body["total"] == 1
    (hit,) = body["papers"]
    assert hit["id"] == paper
    assert hit["title"] == "Optimal Transfers Between Circular Orbits"
    assert hit["authors"] == ["Ada Lovelace"]
    assert hit["has_pdf"] is True
    assert any(s["match"] for s in hit["snippet"])
    detail = api.get(f"/v1/library/papers/{paper}").json()
    assert detail["year"] == 2024
    assert detail["source"] == "local"
    assert detail["text_status"] == "extracted"
    assert detail["pages"] == 2
    assert api.get("/v1/library/papers/999").status_code == 404


def test_uploading_the_same_pdf_again_finds_it(api: TestClient, paper: int, tmp_path: Path) -> None:
    again = upload(api, tmp_path / "transfer.pdf", "renamed.pdf")
    assert again.status_code == 200
    assert again.json() == {
        "paper_id": paper,
        "created": False,
        "message": f"already in the library (same PDF): paper {paper}",
    }


def test_upload_refuses_non_pdfs(api: TestClient, tmp_path: Path) -> None:
    fake = tmp_path / "x.pdf"
    fake.write_text("hello")
    response = upload(api, fake)
    assert response.status_code == 422
    assert response.json()["detail"][0]["type"] == "not_a_pdf"
    assert not list((tmp_path / "data" / "tmp").glob("*"))  # no temp file left


def test_edit_tags_notes_and_filters(api: TestClient, paper: int) -> None:
    response = api.patch(
        f"/v1/library/papers/{paper}",
        json={"tags": ["Thesis", "transfers"], "notes": "check the bi-elliptic case", "year": 1999},
    )
    assert response.status_code == 200
    assert response.json()["tags"] == ["thesis", "transfers"]
    assert api.get("/v1/library/papers", params={"q": "bi-elliptic case"}).json()["total"] == 1
    assert api.get("/v1/library/papers", params={"tag": "thesis"}).json()["total"] == 1
    assert api.get("/v1/library/papers", params={"year_from": 2000}).json()["total"] == 0
    cleared = api.patch(f"/v1/library/papers/{paper}", json={"year": None}).json()
    assert cleared["year"] is None
    assert api.patch(f"/v1/library/papers/{paper}", json={"pages": 3}).status_code == 422
    stats = api.get("/v1/library/stats").json()
    assert stats["total"] == 1
    assert stats["by_source"] == {"local": 1}
    assert stats["tags"] == [{"tag": "thesis", "count": 1}, {"tag": "transfers", "count": 1}]


def test_pdf_is_served_inline_unless_disabled(
    api: TestClient, paper: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    response = api.get(f"/v1/library/papers/{paper}/pdf")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"].startswith("inline;")
    assert response.content == (tmp_path / "transfer.pdf").read_bytes()
    monkeypatch.setenv("ORBITAL_SERVE_PDFS", "0")
    assert api.get(f"/v1/library/papers/{paper}/pdf").status_code == 403


def test_bibtex_export(api: TestClient, paper: int) -> None:
    response = api.get("/v1/library/export.bib")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/x-bibtex")
    assert "attachment" in response.headers["content-disposition"]
    assert "@misc{lovelace2024optimal," in response.text
    by_id = api.get("/v1/library/export.bib", params={"ids": str(paper)}).text
    assert by_id == response.text
    assert api.get("/v1/library/export.bib", params={"ids": "1;DROP"}).status_code == 422


def test_delete(api: TestClient, paper: int) -> None:
    assert api.delete(f"/v1/library/papers/{paper}").status_code == 204
    assert api.delete(f"/v1/library/papers/{paper}").status_code == 404
    assert api.get("/v1/library/papers").json()["total"] == 0


def test_arxiv_search_marks_papers_already_here_and_imports(
    api: TestClient, routes: Routes
) -> None:
    routes.add(
        "https://export.arxiv.org/api/query?search_query=", ARXIV_FEED, "application/atom+xml"
    )
    routes.add("https://export.arxiv.org/api/query?id_list=", ARXIV_FEED, "application/atom+xml")
    found = api.get("/v1/library/arxiv/search", params={"q": "bi-elliptic transfer"}).json()
    assert found["results"][0]["arxiv_id"] == "2508.03466"
    assert found["results"][0]["in_library"] is None
    imported = api.post(
        "/v1/library/import/arxiv", json={"arxiv_id": "2508.03466", "with_pdf": False}
    )
    assert imported.status_code == 201
    paper_id = imported.json()["paper_id"]
    again = api.get("/v1/library/arxiv/search", params={"q": "bi-elliptic transfer"}).json()
    assert again["results"][0]["in_library"] == paper_id  # (served from the day's cache)
    detail = api.get(f"/v1/library/papers/{paper_id}").json()
    assert detail["source_url"] == "https://arxiv.org/abs/2508.03466"
    assert detail["fetch_id"] is not None


def test_ntrs_search_and_import(api: TestClient, routes: Routes) -> None:
    routes.add("https://ntrs.nasa.gov/api/citations/search", NTRS_SEARCH, "application/json")
    routes.add("https://ntrs.nasa.gov/api/citations/19920064136", NTRS_CITATION, "application/json")
    found = api.get("/v1/library/ntrs/search", params={"q": "hohmann transfer"}).json()
    assert found["total"] == 28
    assert [r["ntrs_id"] for r in found["results"]] == ["19650002270", "19920064136"]
    assert found["results"][0]["has_fulltext"] is True
    imported = api.post("/v1/library/import/ntrs", json={"ntrs_id": "19920064136"})
    assert imported.status_code == 201
    detail = api.get(f"/v1/library/papers/{imported.json()['paper_id']}").json()
    assert "(NTRS: OTHER)" in detail["copyright"]
    assert api.post("/v1/library/import/ntrs", json={"ntrs_id": "../x"}).status_code == 422


def test_source_refusals_become_429_with_retry_after(api: TestClient, routes: Routes) -> None:
    routes.add("https://ntrs.nasa.gov/api/citations/search", b"busy", "text/plain", status=503)
    first = api.get("/v1/library/ntrs/search", params={"q": "lunar"})
    assert first.status_code == 502
    assert first.json()["detail"][0]["type"] == "source_failed"
    second = api.get("/v1/library/ntrs/search", params={"q": "orbit"})
    assert second.status_code == 429
    assert second.json()["detail"][0]["type"] == "source_refused"
    assert int(second.headers["retry-after"]) > 0


def test_unreadable_source_answers_are_502(api: TestClient, routes: Routes) -> None:
    routes.add("https://export.arxiv.org/api/query?search_query=", b"<html", "text/html")
    response = api.get("/v1/library/arxiv/search", params={"q": "orbits"})
    assert response.status_code == 502
    assert response.json()["detail"][0]["type"] == "source_error"


def test_ntrs_import_follows_its_redirects(api: TestClient, routes: Routes, tmp_path: Path) -> None:
    record = json.loads(NTRS_SEARCH)["results"][0]
    base = "https://ntrs.nasa.gov/api/citations/19650002270"
    s3 = "https://sti-public.s3.us-gov-west-1.amazonaws.com/19650002270"
    routes.add(base, json.dumps(record).encode(), "application/json")
    routes.redirect(f"{base}/downloads/19650002270.txt", f"{s3}/19650002270.txt?sig=1")
    routes.add(f"{s3}/19650002270.txt", b"ELLIPTIC ORBIT LANDING", "text/plain")
    response = api.post(
        "/v1/library/import/ntrs", json={"ntrs_id": "19650002270", "with_pdf": False}
    )
    assert response.status_code == 201
    assert response.json()["message"] == "added from NASA NTRS and full text, without a PDF"
    assert (
        api.get("/v1/library/papers", params={"q": "elliptic orbit landing"}).json()["total"] == 1
    )


def test_requests_from_other_sites_are_refused(
    api: TestClient, routes: Routes, tmp_path: Path
) -> None:
    pdf = make_pdf(tmp_path / "x.pdf", paper_pages("Planted from elsewhere"))
    for headers in ({"sec-fetch-site": "cross-site"}, {"origin": "https://evil.example"}):
        planted = api.post(
            "/v1/library/import/pdf?filename=x.pdf",
            content=pdf.read_bytes(),
            headers={"content-type": "application/pdf", **headers},
        )
        assert planted.status_code == 403
        assert planted.json()["detail"][0]["type"] == "cross_site"
        search = api.get("/v1/library/arxiv/search", params={"q": "orbits"}, headers=headers)
        assert search.status_code == 403
    assert routes.requested == []  # nothing was downloaded
    own = {"sec-fetch-site": "same-origin", "origin": "http://testserver"}
    assert api.get("/v1/library/stats", headers=own).status_code == 200


def test_uploads_must_be_sent_as_pdf(api: TestClient, tmp_path: Path) -> None:
    pdf = make_pdf(tmp_path / "x.pdf", paper_pages("Sent as text"))
    response = api.post(
        "/v1/library/import/pdf?filename=x.pdf",
        content=pdf.read_bytes(),
        headers={"content-type": "text/plain"},
    )
    assert response.status_code == 415
    assert api.get("/v1/library/stats").json()["total"] == 0


def test_doi_edits_are_normalized_and_kept_unique(api: TestClient, tmp_path: Path) -> None:
    first = upload(api, make_pdf(tmp_path / "a.pdf", paper_pages("First Study"))).json()
    second = upload(api, make_pdf(tmp_path / "b.pdf", paper_pages("Second Study"))).json()
    url = f"/v1/library/papers/{first['paper_id']}"
    edited = api.patch(url, json={"doi": "https://doi.org/10.2514/1.G001234"})
    assert edited.status_code == 200
    assert edited.json()["doi"] == "10.2514/1.g001234"
    assert edited.json()["doi_url"] == "https://doi.org/10.2514/1.g001234"
    clash = api.patch(f"/v1/library/papers/{second['paper_id']}", json={"doi": "10.2514/1.G001234"})
    assert clash.status_code == 409
    assert clash.json()["detail"][0]["type"] == "duplicate_doi"
    assert api.patch(url, json={"doi": "not a doi"}).status_code == 422
    assert api.patch(url, json={"doi": ""}).json()["doi"] is None


def test_search_results_say_whether_the_paper_here_has_its_pdf(
    api: TestClient, routes: Routes
) -> None:
    routes.add(
        "https://export.arxiv.org/api/query?search_query=", ARXIV_FEED, "application/atom+xml"
    )
    routes.add("https://export.arxiv.org/api/query?id_list=", ARXIV_FEED, "application/atom+xml")
    api.post("/v1/library/import/arxiv", json={"arxiv_id": "2508.03466", "with_pdf": False})
    (result,) = api.get("/v1/library/arxiv/search", params={"q": "genetic"}).json()["results"]
    assert result["in_library"] is not None
    assert result["in_library_has_pdf"] is False


# ---------------------------------------------------------------- the orbital command


def test_cli_library_round_trip(
    isolated_data_dir: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from orbital.cli import main

    folder = tmp_path / "papers"
    folder.mkdir()
    make_pdf(folder / "one.pdf", paper_pages("Orbit Raising with Low Thrust"))
    make_pdf(folder / "two.pdf", paper_pages("Phasing for Rendezvous", body="phasing orbits " * 40))
    (folder / "notes.txt").write_text("not a pdf")
    assert main(["library", "import", str(folder)]) == 0
    out = capsys.readouterr().out
    assert out.count("+ ") == 2
    assert main(["library", "import", str(folder / "one.pdf")]) == 0
    assert capsys.readouterr().out.startswith("= one.pdf: paper 1, already in the library")
    assert main(["library", "search", "phasing"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("1 paper(s)")
    assert "[phasing]" in out.lower()
    out_file = tmp_path / "lib.bib"
    assert main(["library", "export", "--out", str(out_file)]) == 0
    assert out_file.read_text().count("@misc{") == 2
    assert main(["library", "stats"]) == 0
    assert capsys.readouterr().out.splitlines()[-1].startswith("2 papers: 2 local")


def test_cli_arxiv_and_ntrs(
    isolated_data_dir: Path, routes: Routes, capsys: pytest.CaptureFixture[str]
) -> None:
    from orbital.cli import main

    routes.add(
        "https://export.arxiv.org/api/query?search_query=", ARXIV_FEED, "application/atom+xml"
    )
    routes.add("https://export.arxiv.org/api/query?id_list=", ARXIV_FEED, "application/atom+xml")
    routes.add("https://ntrs.nasa.gov/api/citations/19920064136", NTRS_CITATION, "application/json")
    transport = httpx.MockTransport(routes.handle)
    assert main(["library", "arxiv", "bi-elliptic transfer"], transport=transport) == 0
    assert "2508.03466  A Genetic Algorithm" in capsys.readouterr().out
    assert main(["library", "add-arxiv", "2508.03466", "--no-pdf"], transport=transport) == 0
    assert "added from arXiv, metadata only" in capsys.readouterr().out
    assert main(["library", "add-ntrs", "19920064136", "nonsense"], transport=transport) == 4
    captured = capsys.readouterr()
    assert "added from NASA NTRS, without a PDF" in captured.out
    assert "! nonsense: an NTRS id is a number" in captured.err
