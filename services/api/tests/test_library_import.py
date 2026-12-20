"""arXiv and NTRS parsing (real responses) and the importers (scripted transport)."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest
from pdf_factory import make_pdf, paper_pages

from orbital.ingest import Downloader
from orbital.library.importers import (
    ARXIV_LICENSE,
    import_arxiv,
    import_local_pdf,
    import_ntrs,
    search_arxiv,
    search_ntrs,
)
from orbital.library.sources import (
    SourceError,
    arxiv_id,
    arxiv_search_url,
    ntrs_record_url,
    ntrs_search_url,
    parse_arxiv_feed,
    parse_ntrs_citation,
    parse_ntrs_search,
)
from orbital.library.store import Library
from orbital.storage import open_database

FIXTURES = Path(__file__).parent / "fixtures"
ARXIV_FEED = (FIXTURES / "arxiv_search.xml").read_bytes()
NTRS_SEARCH = (FIXTURES / "ntrs_search.json").read_bytes()
NTRS_CITATION = (FIXTURES / "ntrs_citation.json").read_bytes()
S3 = "https://sti-public.s3.us-gov-west-1.amazonaws.com"

# ---------------------------------------------------------------- parsing


def test_parse_a_real_arxiv_feed() -> None:
    entries, total = parse_arxiv_feed(ARXIV_FEED)
    assert total == 1
    (entry,) = entries
    assert entry.arxiv_id == "2508.03466"
    assert entry.version == 1
    assert entry.title.startswith("A Genetic Algorithm Framework for Optimizing Three-Impulse")
    assert entry.authors == ["Phuc Hao Do", "Tran Duc Le"]
    assert entry.published == "2025-08-05"
    assert entry.year == 2025
    assert entry.primary_category == "astro-ph.EP"
    assert entry.abs_url == "https://arxiv.org/abs/2508.03466"
    assert entry.pdf_url == "https://arxiv.org/pdf/2508.03466v1"
    assert entry.abstract.startswith("Orbital maneuver planning is a critical aspect")


def test_arxiv_errors_and_garbage_are_source_errors() -> None:
    error_feed = (
        b'<feed xmlns="http://www.w3.org/2005/Atom"><entry>'
        b"<id>http://arxiv.org/api/errors#incorrect_id_format_for_1234</id>"
        b"<summary>incorrect id format for 1234</summary></entry></feed>"
    )
    with pytest.raises(SourceError, match="incorrect id format"):
        parse_arxiv_feed(error_feed)
    with pytest.raises(SourceError, match="not Atom XML"):
        parse_arxiv_feed(b"<html>busy</html")


def test_arxiv_query_urls() -> None:
    url = arxiv_search_url('"bi-elliptic transfer" optimal', 10)
    assert url.startswith("https://export.arxiv.org/api/query?search_query=")
    assert "all%3A%22bi%20elliptic%20transfer%22%20AND%20all%3Aoptimal" in url
    assert "max_results=10" in url
    with pytest.raises(ValueError, match="at least one word"):
        arxiv_search_url("  ", 5)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2508.03466", "2508.03466"),
        ("arXiv:2508.03466v2", "2508.03466"),
        ("https://arxiv.org/abs/2508.03466v1", "2508.03466"),
        ("astro-ph/0601001", "astro-ph/0601001"),
        ("not an id", None),
    ],
)
def test_arxiv_ids(raw: str, expected: str | None) -> None:
    assert arxiv_id(raw) == expected


def test_parse_a_real_ntrs_search() -> None:
    records, total = parse_ntrs_search(NTRS_SEARCH)
    assert total == 28
    report, article = records
    assert report.ntrs_id == "19650002270"
    assert report.authors == ["Barker, L. K."]
    assert report.year == 1964
    assert report.report_number == "NASA-TN-D-2520"
    assert report.copyright.startswith("U.S. Government work: public use permitted.")
    assert (
        report.pdf_url
        == "https://ntrs.nasa.gov/api/citations/19650002270/downloads/19650002270.pdf"
    )
    assert report.fulltext_url is not None
    assert report.citation_url == "https://ntrs.nasa.gov/citations/19650002270"
    assert article.ntrs_id == "19920064136"
    assert article.pdf_url is None
    assert "(NTRS: OTHER)" in article.copyright


def test_parse_a_real_ntrs_record() -> None:
    record = parse_ntrs_citation(NTRS_CITATION)
    assert record.title == "Simple proof of the global optimality of the Hohmann transfer"
    assert record.venue == "Journal of Guidance, Control, and Dynamics"
    assert record.year == 1992


def test_ntrs_urls() -> None:
    assert ntrs_record_url("19650002270") == "https://ntrs.nasa.gov/api/citations/19650002270"
    with pytest.raises(ValueError, match="is a number"):
        ntrs_record_url("../admin")
    assert "q=%22hohmann+transfer%22&page.size=5" in ntrs_search_url('"hohmann transfer"', 5)


# ---------------------------------------------------------------- importing


class Routes:
    """A scripted web: URL prefix → response, and the URLs requested."""

    def __init__(self) -> None:
        self.routes: dict[str, Callable[[httpx.Request], httpx.Response]] = {}
        self.requested: list[str] = []

    def add(self, prefix: str, content: bytes, content_type: str, status: int = 200) -> None:
        self.routes[prefix] = lambda _r: httpx.Response(
            status, content=content, headers={"content-type": content_type}
        )

    def redirect(self, prefix: str, location: str) -> None:
        self.routes[prefix] = lambda _r: httpx.Response(302, headers={"location": location})

    def handle(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requested.append(url)
        for prefix in sorted(self.routes, key=len, reverse=True):
            if url.startswith(prefix):
                return self.routes[prefix](request)
        raise AssertionError(f"unexpected request: {url}")


@pytest.fixture
def routes() -> Routes:
    return Routes()


@pytest.fixture
def env(tmp_path: Path, routes: Routes) -> Iterator[tuple[Library, Downloader]]:
    conn = open_database(tmp_path)
    now = [1_800_000_000.0]

    def sleep(seconds: float) -> None:
        now[0] += seconds

    downloader = Downloader(
        conn,
        tmp_path,
        transport=httpx.MockTransport(routes.handle),
        clock=lambda: now[0],
        sleep=sleep,
    )
    with downloader:
        yield Library(conn, tmp_path), downloader


def pdf_bytes(tmp_path: Path, title: str, **meta: str) -> bytes:
    path = make_pdf(tmp_path / f"{abs(hash(title))}.pdf", paper_pages(title), meta or None)
    return path.read_bytes()


def test_import_a_local_pdf(env: tuple[Library, Downloader], tmp_path: Path) -> None:
    library, _ = env
    source = make_pdf(tmp_path / "Orbit_Notes.pdf", paper_pages("Notes on Orbit Raising"))
    result = import_local_pdf(library, source, "Orbit_Notes.pdf")
    assert result.created
    assert result.message == "added: text extracted from 2 pages"
    paper = library.get(result.paper_id)
    assert paper is not None
    assert paper.source == "local"
    assert paper.pdf_path is not None
    assert paper.pdf_path.startswith("papers/local/")
    assert (tmp_path / paper.pdf_path).read_bytes() == source.read_bytes()
    assert library.search('"hohmann transfer is optimal"')[1] == 1
    again = import_local_pdf(library, source, "copy.pdf")
    assert not again.created
    assert again.paper_id == result.paper_id


def test_local_import_refuses_non_pdfs(env: tuple[Library, Downloader], tmp_path: Path) -> None:
    library, _ = env
    fake = tmp_path / "notes.pdf"
    fake.write_text("just text")
    with pytest.raises(ValueError, match="is not a PDF"):
        import_local_pdf(library, fake, "notes.pdf")


def test_a_local_scan_is_flagged(env: tuple[Library, Downloader], tmp_path: Path) -> None:
    library, _ = env
    scan = make_pdf(tmp_path / "scan.pdf", [[], []])
    result = import_local_pdf(library, scan, "Old_Report.pdf")
    assert result.message.startswith("added: no text layer")
    paper = library.get(result.paper_id)
    assert paper is not None
    assert paper.title == "Old Report"
    assert paper.text_status == "no_text_layer"


def test_import_from_arxiv_with_pdf(
    env: tuple[Library, Downloader], routes: Routes, tmp_path: Path
) -> None:
    library, downloader = env
    routes.add(
        "https://export.arxiv.org/api/query?id_list=2508.03466", ARXIV_FEED, "application/atom+xml"
    )
    routes.add(
        "https://arxiv.org/pdf/2508.03466v1",
        pdf_bytes(
            tmp_path,
            "Genetic algorithms",
            **{"/License": "http://creativecommons.org/licenses/by/4.0/"},
        ),
        "application/pdf",
    )
    result = import_arxiv(library, downloader, "arXiv:2508.03466")
    assert result.created
    assert result.message == "added from arXiv, with its PDF (2 pages)"
    paper = library.get(result.paper_id)
    assert paper is not None
    assert paper.arxiv_id == "2508.03466"
    assert paper.year == 2025
    assert paper.authors == ["Phuc Hao Do", "Tran Duc Le"]
    assert paper.source_url == "https://arxiv.org/abs/2508.03466"
    assert paper.pdf_path is not None
    assert paper.pdf_path.startswith("raw/arxiv/")
    assert paper.license == "http://creativecommons.org/licenses/by/4.0/"
    assert paper.fetch_id is not None
    assert library.search("hohmann")[1] == 1  # the PDF's text is indexed

    calls = len(routes.requested)
    again = import_arxiv(library, downloader, "2508.03466v1")
    assert not again.created
    assert len(routes.requested) == calls  # found locally, nothing downloaded


def test_import_from_arxiv_metadata_only(env: tuple[Library, Downloader], routes: Routes) -> None:
    library, downloader = env
    routes.add(
        "https://export.arxiv.org/api/query?id_list=2508.03466", ARXIV_FEED, "application/atom+xml"
    )
    result = import_arxiv(library, downloader, "2508.03466", with_pdf=False)
    paper = library.get(result.paper_id)
    assert paper is not None
    assert paper.pdf_path is None
    assert paper.text_status == "no_text"
    assert paper.license == ARXIV_LICENSE
    assert library.search('"orbital maneuver planning"')[1] == 1  # the abstract is indexed


def test_an_arxiv_id_that_does_not_exist(env: tuple[Library, Downloader], routes: Routes) -> None:
    library, downloader = env
    empty = b'<feed xmlns="http://www.w3.org/2005/Atom"></feed>'
    routes.add(
        "https://export.arxiv.org/api/query?id_list=2501.00001", empty, "application/atom+xml"
    )
    with pytest.raises(SourceError, match=r"has no paper 2501.00001"):
        import_arxiv(library, downloader, "2501.00001")
    with pytest.raises(ValueError, match="not an arXiv id"):
        import_arxiv(library, downloader, "hello")


def test_a_local_pdf_found_again_on_arxiv(
    env: tuple[Library, Downloader], routes: Routes, tmp_path: Path
) -> None:
    library, downloader = env
    local = make_pdf(
        tmp_path / "ga.pdf",
        paper_pages("Genetic"),
        {"/arXivID": "https://arxiv.org/abs/2508.03466v1"},
    )
    first = import_local_pdf(library, local, "ga.pdf")
    again = import_arxiv(library, downloader, "2508.03466")
    assert not again.created
    assert again.paper_id == first.paper_id
    assert routes.requested == []


def test_search_arxiv_and_ntrs(env: tuple[Library, Downloader], routes: Routes) -> None:
    _, downloader = env
    routes.add(
        "https://export.arxiv.org/api/query?search_query=", ARXIV_FEED, "application/atom+xml"
    )
    routes.add("https://ntrs.nasa.gov/api/citations/search", NTRS_SEARCH, "application/json")
    entries, _ = search_arxiv(downloader, "bi-elliptic transfer")
    records, total = search_ntrs(downloader, "hohmann transfer")
    assert entries[0].arxiv_id == "2508.03466"
    assert total == 28
    assert [r.ntrs_id for r in records] == ["19650002270", "19920064136"]


def test_import_from_ntrs_with_full_text_and_pdf(
    env: tuple[Library, Downloader], routes: Routes, tmp_path: Path
) -> None:
    library, downloader = env
    record = json.loads(NTRS_SEARCH)["results"][0]  # 19650002270, with downloads
    base = "https://ntrs.nasa.gov/api/citations/19650002270"
    routes.add(base, json.dumps(record).encode(), "application/json")
    routes.redirect(f"{base}/downloads/19650002270.txt", f"{S3}/19650002270/19650002270.txt?sig=1")
    routes.redirect(f"{base}/downloads/19650002270.pdf", f"{S3}/19650002270/19650002270.pdf?sig=2")
    routes.add(
        f"{S3}/19650002270/19650002270.txt",
        b"LUNAR LANDING TECHNIQUE from an elliptic orbit",
        "text/plain",
    )
    routes.add(
        f"{S3}/19650002270/19650002270.pdf", pdf_bytes(tmp_path, "Lunar landing"), "application/pdf"
    )

    result = import_ntrs(library, downloader, "19650002270")
    assert result.message == "added from NASA NTRS and full text, with its PDF"
    paper = library.get(result.paper_id)
    assert paper is not None
    assert paper.ntrs_id == "19650002270"
    assert paper.report_number == "NASA-TN-D-2520"
    assert paper.text_source == "ntrs_fulltext"
    assert paper.copyright is not None
    assert paper.copyright.startswith("U.S. Government work")
    assert paper.pdf_path is not None
    assert paper.pdf_path.startswith("raw/ntrs/")
    assert paper.pages == 2
    assert library.search('"landing technique"')[1] == 1


def test_import_from_ntrs_metadata_only(env: tuple[Library, Downloader], routes: Routes) -> None:
    library, downloader = env
    routes.add("https://ntrs.nasa.gov/api/citations/19920064136", NTRS_CITATION, "application/json")
    result = import_ntrs(library, downloader, "19920064136")
    assert result.message == "added from NASA NTRS, without a PDF"
    paper = library.get(result.paper_id)
    assert paper is not None
    assert paper.venue == "Journal of Guidance, Control, and Dynamics"
    assert paper.copyright is not None
    assert "(NTRS: OTHER)" in paper.copyright
    again = import_ntrs(library, downloader, "19920064136")
    assert not again.created


def test_arxiv_queries_drop_common_words_outside_phrases() -> None:
    assert arxiv_search_url("hohmann and transfer") == arxiv_search_url("hohmann transfer")
    assert "all%3A%22guidance%20and%20control%22" in arxiv_search_url('"guidance and control"')
    with pytest.raises(ValueError, match="other than common words"):
        arxiv_search_url("the of and")


def test_ntrs_markup_becomes_text() -> None:
    record = json.loads(NTRS_CITATION)
    record["title"] = "A Search for Low <img src='delta.gif'>V Earth-to-Moon Trajectories"
    record["abstract"] = "H<sub>2</sub>O &amp; a < b"
    parsed = parse_ntrs_citation(json.dumps(record).encode())
    assert parsed.title == "A Search for Low \u0394V Earth-to-Moon Trajectories"
    assert parsed.abstract == "H2O & a < b"


@pytest.mark.parametrize("with_pdf", [True, False])
def test_an_ntrs_record_with_dead_file_links_is_still_added(
    env: tuple[Library, Downloader], routes: Routes, with_pdf: bool
) -> None:
    library, downloader = env
    record = json.loads(NTRS_SEARCH)["results"][0]  # 19650002270, with downloads
    base = "https://ntrs.nasa.gov/api/citations/19650002270"
    routes.add(base, json.dumps(record).encode(), "application/json")
    routes.add(f"{base}/downloads/", b"<Error>NoSuchKey</Error>", "application/xml", status=404)
    result = import_ntrs(library, downloader, "19650002270", with_pdf=with_pdf)
    assert result.created
    missing = "the full text (HTTP 404) and the PDF (HTTP 404)" if with_pdf else "the full text"
    assert missing in result.message
    paper = library.get(result.paper_id)
    assert paper is not None
    assert (paper.pdf_path, paper.text_status) == (None, "no_text")


def test_importing_again_with_the_pdf_adds_it(
    env: tuple[Library, Downloader], routes: Routes, tmp_path: Path
) -> None:
    library, downloader = env
    routes.add(
        "https://export.arxiv.org/api/query?id_list=2508.03466", ARXIV_FEED, "application/atom+xml"
    )
    first = import_arxiv(library, downloader, "2508.03466", with_pdf=False)
    library.update(first.paper_id, tags=["keep"], notes="my notes")
    routes.add(
        "https://arxiv.org/pdf/2508.03466", pdf_bytes(tmp_path, "Genetic search"), "application/pdf"
    )
    again = import_arxiv(library, downloader, "2508.03466")
    assert (again.paper_id, again.created) == (first.paper_id, False)
    assert "its PDF was added" in again.message
    paper = library.get(first.paper_id)
    assert paper is not None
    assert paper.pdf_path is not None
    assert (paper.tags, paper.notes, paper.text_status) == (["keep"], "my notes", "extracted")


def test_an_ntrs_paper_gets_its_pdf_later(
    env: tuple[Library, Downloader], routes: Routes, tmp_path: Path
) -> None:
    library, downloader = env
    record = json.loads(NTRS_SEARCH)["results"][0]
    base = "https://ntrs.nasa.gov/api/citations/19650002270"
    routes.add(base, json.dumps(record).encode(), "application/json")
    routes.add(f"{base}/downloads/19650002270.txt", b"LUNAR LANDING", "text/plain")
    routes.add(
        f"{base}/downloads/19650002270.pdf", pdf_bytes(tmp_path, "Landing"), "application/pdf"
    )
    first = import_ntrs(library, downloader, "19650002270", with_pdf=False)
    again = import_ntrs(library, downloader, "19650002270")
    assert (again.paper_id, again.created) == (first.paper_id, False)
    paper = library.get(first.paper_id)
    assert paper is not None
    assert paper.pdf_path is not None
    assert paper.text_source == "ntrs_fulltext"  # NASA's text stays the indexed one


def test_an_uploaded_pdf_completes_a_paper_without_one(
    env: tuple[Library, Downloader], routes: Routes, tmp_path: Path
) -> None:
    library, downloader = env
    routes.add(
        "https://export.arxiv.org/api/query?id_list=2508.03466", ARXIV_FEED, "application/atom+xml"
    )
    first = import_arxiv(library, downloader, "2508.03466", with_pdf=False)
    pages = paper_pages("Genetic")
    pages[0].insert(0, "arXiv:2508.03466v1  [astro-ph.EP]  5 Aug 2025")
    upload = make_pdf(tmp_path / "2508.03466v1.pdf", pages)
    result = import_local_pdf(library, upload, "2508.03466v1.pdf")
    assert (result.paper_id, result.created) == (first.paper_id, False)
    paper = library.get(first.paper_id)
    assert paper is not None
    assert paper.pdf_path is not None
    assert (tmp_path / paper.pdf_path).exists()


def test_an_id_read_from_the_page_never_refuses_an_upload(
    env: tuple[Library, Downloader], tmp_path: Path
) -> None:
    library, _ = env
    original = make_pdf(
        tmp_path / "a.pdf", paper_pages("Original Paper"), {"/DOI": "10.2514/1.G001234"}
    )
    first = import_local_pdf(library, original, "a.pdf")
    pages = paper_pages("A Reply to the Original Paper")
    pages[0].insert(1, "DOI: 10.2514/1.G001234")  # the page names the other paper's DOI
    reply = import_local_pdf(library, make_pdf(tmp_path / "b.pdf", pages), "b.pdf")
    assert reply.created
    assert reply.paper_id != first.paper_id
    assert f"its doi is paper {first.paper_id}'s, so it was left out" in reply.message
    stored = library.get(reply.paper_id)
    assert stored is not None
    assert stored.doi is None
    assert stored.pdf_path is not None
    assert (tmp_path / stored.pdf_path).exists()
