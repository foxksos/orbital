"""The paper library: PDF extraction, adding, duplicates, search, edits, BibTeX."""

from __future__ import annotations

from pathlib import Path

import pytest
from pdf_factory import make_pdf, paper_pages

from orbital.library.bibtex import export
from orbital.library.pdf import extract_pdf, normalize_doi
from orbital.library.store import DuplicatePaper, Filters, Library, PaperInput, fts_query
from orbital.storage import open_database

# ---------------------------------------------------------------- PDF extraction


def test_extracts_text_title_authors_and_ids_from_metadata(tmp_path: Path) -> None:
    pdf = make_pdf(
        tmp_path / "a.pdf",
        paper_pages("A Study of Bi-elliptic Transfers"),
        {
            "/Title": "A Study of Bi-elliptic Transfers",
            "/Author": "Ada Lovelace; Grace Hopper",
            "/CreationDate": "D:20240102030405Z",
            "/Creator": "LaTeX with hyperref",
            "/arXivID": "https://arxiv.org/abs/2401.01234v2",
            "/License": "http://creativecommons.org/licenses/by/4.0/",
        },
    )
    info = extract_pdf(pdf, "fallback")
    assert info.status == "extracted"
    assert info.pages == 2
    assert info.title == "A Study of Bi-elliptic Transfers"
    assert info.authors == ["Ada Lovelace", "Grace Hopper"]
    assert info.year == 2024
    assert info.arxiv_id == "2401.01234"
    assert info.license == "http://creativecommons.org/licenses/by/4.0/"
    assert "Hohmann transfer is optimal" in info.text


def test_ids_cited_in_the_text_are_not_the_papers_own(tmp_path: Path) -> None:
    pages = paper_pages("Transfers")
    pages[-1] += ["References", "[1] Smith, arXiv:2502.00398, 2025.", "[2] doi:10.2514/1.99999"]
    info = extract_pdf(make_pdf(tmp_path / "b.pdf", pages), "b")
    assert info.arxiv_id is None
    assert info.doi is None  # a DOI counts only on the first page


def test_stamp_line_and_first_page_doi(tmp_path: Path) -> None:
    pages = paper_pages("Lambert Problems Revisited")
    pages[0] = [
        "arXiv:2508.03466v1  [astro-ph.EP]  5 Aug 2025",
        "Lambert Problems Revisited",
        "https://doi.org/10.2514/1.G001234.",
        *pages[0][1:],
    ]
    info = extract_pdf(make_pdf(tmp_path / "c.pdf", pages), "c")
    assert info.arxiv_id == "2508.03466"
    assert info.year == 2025
    assert info.doi == "10.2514/1.g001234"
    assert info.title == "Lambert Problems Revisited"


def test_a_scan_is_flagged(tmp_path: Path) -> None:
    info = extract_pdf(make_pdf(tmp_path / "scan.pdf", [[], [], []]), "scan")
    assert info.status == "no_text_layer"
    assert info.pages == 3
    assert info.title == "scan"


def test_a_broken_file_fails_softly(tmp_path: Path) -> None:
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"%PDF-1.4 this is not really a pdf")
    info = extract_pdf(broken, "broken")
    assert info.status == "failed"
    assert info.title == "broken"


def test_unusable_metadata_titles_fall_back_to_the_first_line(tmp_path: Path) -> None:
    pdf = make_pdf(
        tmp_path / "d.pdf",
        paper_pages("Phasing Maneuvers for Rendezvous"),
        {"/Title": "Microsoft Word - draft7.docx"},
    )
    assert extract_pdf(pdf, "d").title == "Phasing Maneuvers for Rendezvous"


def test_a_page_in_one_size_gives_its_first_line_not_the_whole_page(tmp_path: Path) -> None:
    pages = [
        ["Low Thrust Spiral Transfers 1797734417611", "Continuous low thrust raises the orbit."]
    ]
    info = extract_pdf(make_pdf(tmp_path / "k.pdf", pages, {"/Author": "E2E Tester"}), "k.pdf")
    assert info.title == "Low Thrust Spiral Transfers 1797734417611"
    assert info.authors == []  # names have no digits


def test_template_metadata_gives_way_to_the_largest_text(tmp_path: Path) -> None:
    pages = paper_pages("x")
    pages[0] = [
        (9, "Proceedings of a Workshop, 2007"),
        (18, "Low-Thrust Geosynchronous Transfer Experience"),
        (12, "Mark Poole and Monte Ho"),
        *pages[0][1:],
    ]
    meta = {
        "/Title": "Proceedings Template - WORD",
        "/Author": "End User Computing Services",
        "/Creator": "Acrobat PDFMaker 7.0.7 for Word",
        "/CreationDate": "D:20070815075302-07'00'",
    }
    info = extract_pdf(make_pdf(tmp_path / "e.pdf", pages, meta), "e.pdf")
    assert info.title == "Low-Thrust Geosynchronous Transfer Experience"
    assert info.authors == []  # an account name, not a person
    assert info.year == 2007  # Word made the file: its creation date is the paper's


def test_bylines_and_report_numbers_are_cut_from_titles(tmp_path: Path) -> None:
    pages = paper_pages("x")
    pages[0] = [
        (14, "AAS 24-337 AN ORBIT DETERMINATION STUDY FOR"),
        (14, "RENDEZVOUS IN A HALO ORBIT By David C. Woffinden"),
        *pages[0][1:],
    ]
    info = extract_pdf(make_pdf(tmp_path / "f.pdf", pages), "f.pdf")
    assert info.title == "AN ORBIT DETERMINATION STUDY FOR RENDEZVOUS IN A HALO ORBIT"

    pages[0] = [(12, "Telescope Orbit Determination Analysis"), (12, "Sungpil Yoon"), *pages[0][2:]]
    info = extract_pdf(make_pdf(tmp_path / "g.pdf", pages, {"/Author": "Sungpil Yoon"}), "g")
    assert info.title == "Telescope Orbit Determination Analysis"
    assert info.authors == ["Sungpil Yoon"]


def test_a_scanned_reports_dates_and_file_name(tmp_path: Path) -> None:
    pages = paper_pages("x")
    pages[0] = [(16, "SHUTTLE RENDEZVOUS TARGETING"), "MAY 1972", *pages[0][1:]]
    scan = {"/Producer": "Adobe Acrobat 9.33 Paper Capture Plug-in", "/CreationDate": "D:20120503"}
    info = extract_pdf(make_pdf(tmp_path / "h.pdf", pages, scan), "h.pdf")
    assert info.title == "SHUTTLE RENDEZVOUS TARGETING"
    assert info.year == 1972  # the date on the title page, not the scan's

    pages[0] = [(16, "HLI NfSV ALABAMA"), *pages[0][2:]]  # OCR noise
    pdf = make_pdf(tmp_path / "i.pdf", pages, scan)
    info = extract_pdf(pdf, "Rendezvous_compatible_orbits.pdf")
    assert info.title == "Rendezvous compatible orbits"
    assert info.year is None  # the creation date is when it was scanned


def test_the_title_comes_after_nasas_cover_notice(tmp_path: Path) -> None:
    notice = [(13, "General Disclaimer"), "One or more of the Following Statements may affect"]
    pages = [notice * 10, [(15, "RENDEZVOUS COMPATIBLE ORBITS"), *paper_pages("x")[0][1:]]]
    info = extract_pdf(make_pdf(tmp_path / "j.pdf", pages), "19650002270.pdf")
    assert info.title == "RENDEZVOUS COMPATIBLE ORBITS"


@pytest.mark.parametrize(
    "title",
    [
        "GOES-16 ABI navigation assessment",
        "APOLLO 11 MISSION REPORT",
        "NASA JPL DSN Tracking of Voyager 2",
        "GPS L1 C/A Signal Acquisition Methods",
        "Star identification by template matching",
    ],
)
def test_real_titles_survive_as_metadata_and_as_page_text(tmp_path: Path, title: str) -> None:
    pages = paper_pages("x")
    pages[0] = [(16, title), (12, "John Smith and Jane Doe"), *pages[0][1:]]
    assert extract_pdf(make_pdf(tmp_path / "m.pdf", pages, {"/Title": title}), "m").title == title
    assert extract_pdf(make_pdf(tmp_path / "p.pdf", pages), "p.pdf").title == title


def test_a_byline_of_names_is_cut_but_a_title_word_is_not(tmp_path: Path) -> None:
    pages = paper_pages("x")
    pages[0] = [(16, "TRANSFER ORBIT MISSION I M Walters, J F Baker"), *pages[0][1:]]
    assert extract_pdf(make_pdf(tmp_path / "a.pdf", pages), "a.pdf").title == (
        "TRANSFER ORBIT MISSION"
    )


@pytest.mark.parametrize(
    ("line", "year"),
    [
        ("June 1963", 1963),
        ("MAY 1972", 1972),
        ("29 Sept. 1990", 1990),
        ("Mars 2020 Mission Overview", None),
        ("Juno 2016 results", None),
    ],
)
def test_only_real_month_names_date_a_title_page(
    tmp_path: Path, line: str, year: int | None
) -> None:
    pages = paper_pages("x")
    pages[0] = [(16, "Rendezvous Targeting for Circular Orbits"), line, *pages[0][1:]]
    assert extract_pdf(make_pdf(tmp_path / "y.pdf", pages), "y.pdf").year == year


@pytest.mark.parametrize(
    ("meta", "authors"),
    [
        ("John Smith, Jane Doe", ["John Smith", "Jane Doe"]),
        ("A. Author, B. Author, C. Author", ["A. Author", "B. Author", "C. Author"]),
        ("Smith, John and Doe, Jane", ["Smith, John", "Doe, Jane"]),
        ("John Smith, Jr.", ["John Smith, Jr."]),
    ],
)
def test_comma_separated_authors(tmp_path: Path, meta: str, authors: list[str]) -> None:
    pdf = make_pdf(tmp_path / "c.pdf", paper_pages("Orbit Raising Notes"), {"/Author": meta})
    assert extract_pdf(pdf, "c").authors == authors


def test_ids_quoted_on_the_first_page_are_not_the_papers_own(tmp_path: Path) -> None:
    pages = paper_pages("x")
    pages[0] = [
        "Reply to a comment on low-thrust spirals",
        "This note answers the comment at https://arxiv.org/abs/2301.12345 on our",
        "earlier paper, doi:10.2514/1.G001234, published last year.",
        *pages[0][1:],
    ]
    info = extract_pdf(make_pdf(tmp_path / "r.pdf", pages), "r.pdf")
    assert (info.arxiv_id, info.doi) == (None, None)
    pages[0].insert(1, "DOI: 10.2514/1.G009999")  # a labelled DOI line in the header
    info = extract_pdf(make_pdf(tmp_path / "s.pdf", pages), "s.pdf")
    assert (info.doi, info.doi_from_text) == ("10.2514/1.g009999", True)


@pytest.mark.parametrize(
    ("raw", "doi"),
    [
        ("https://doi.org/10.2514/1.G001234.", "10.2514/1.g001234"),
        ("doi:10.1016/j.actaastro.2020.01.001)", "10.1016/j.actaastro.2020.01.001"),
        ("no doi here", None),
    ],
)
def test_normalize_doi(raw: str, doi: str | None) -> None:
    assert normalize_doi(raw) == doi


# ---------------------------------------------------------------- the store


@pytest.fixture
def library(tmp_path: Path) -> Library:
    return Library(open_database(tmp_path), tmp_path)


def add(library: Library, title: str, body: str = "", **fields: object) -> int:
    values: dict[str, object] = {"title": title, "source": "local", "text_status": "extracted"}
    values.update(fields)
    return library.add(PaperInput(**values), body)  # type: ignore[arg-type]


def test_add_and_get(library: Library) -> None:
    paper_id = add(
        library,
        "Optimal Two-Impulse Transfers",
        authors=["L. K. Barker", "J. Doe"],
        year=1964,
        doi="10.1/x",
    )
    paper = library.get(paper_id)
    assert paper is not None
    assert paper.authors == ["L. K. Barker", "J. Doe"]
    assert paper.year == 1964
    assert paper.tags == []
    assert library.get(9999) is None


@pytest.mark.parametrize(
    ("fields", "duplicate_of"),
    [
        ({"doi": "10.1/x"}, "doi"),
        ({"arxiv_id": "2401.01234"}, "arxiv id"),
        ({"ntrs_id": "19650002270"}, "ntrs id"),
        ({"pdf_sha256": "abc"}, "PDF"),
    ],
)
def test_duplicates_are_found_not_added(
    library: Library, fields: dict[str, str], duplicate_of: str
) -> None:
    first = add(library, "First", **fields)
    with pytest.raises(DuplicatePaper) as duplicate:
        add(library, "Second", **fields)
    assert duplicate.value.existing_id == first
    assert duplicate.value.field_name == duplicate_of
    assert library.stats()["total"] == 1


def test_phrase_search_ranks_title_matches_first(library: Library) -> None:
    in_body = add(library, "Lunar Landing Techniques", "a hohmann transfer to the moon")
    in_title = add(library, "The Hohmann Transfer Revisited", "two impulses")
    add(library, "Hohmann and Others", "transfer windows")  # words apart: no phrase match
    hits, total = library.search('"hohmann transfer"')
    assert total == 2
    assert [h.paper.id for h in hits] == [in_title, in_body]
    body_hit = next(h for h in hits if h.paper.id == in_body)
    assert any(s.match and s.text.lower() == "hohmann transfer" for s in body_hit.snippet)


def test_stemming_hyphens_and_prefixes(library: Library) -> None:
    paper = add(library, "Bi-elliptic transfers to geostationary orbit")
    for text in ("transfer", "bi-elliptic", "geostat", "Geostationary orbits"):
        hits, _ = library.search(text)
        assert [h.paper.id for h in hits] == [paper], text


def test_queries_never_reach_fts_syntax_raw() -> None:
    assert fts_query('"hohmann transfer" geostat') == '"hohmann transfer" "geostat"*'
    # Operators and column filters arrive quoted, as plain words.
    assert fts_query("NEAR(a b) OR title:x") == '"NEAR a" "b" "OR" "title x"'
    assert fts_query("bi-elliptic") == '"bi elliptic"'
    assert fts_query('"unclosed phrase') == '"unclosed phrase"'
    assert fts_query("  ()*: ") is None


def test_filters(library: Library) -> None:
    old = add(library, "Old Transfer Study", authors=["Barker, L. K."], year=1964, source="ntrs")
    new = add(library, "New Transfer Study", authors=["Ada Lovelace"], year=2025, source="arxiv")
    library.update(new, tags=["Thesis", "transfers"])
    assert [h.paper.id for h in library.search("transfer", Filters(year_to=2000))[0]] == [old]
    assert [h.paper.id for h in library.search("", Filters(source="arxiv"))[0]] == [new]
    assert [h.paper.id for h in library.search("", Filters(tag="thesis"))[0]] == [new]
    assert [h.paper.id for h in library.search("", Filters(author="barker"))[0]] == [old]
    assert library.search("", Filters(author="100%_"))[1] == 0


def test_listing_without_a_query_is_newest_first(library: Library) -> None:
    a = add(library, "A", abstract="first abstract")
    b = add(library, "B")
    hits, total = library.search("")
    assert total == 2
    assert [h.paper.id for h in hits] == [b, a]
    assert hits[1].snippet[0].text == "first abstract"


def test_edits_reach_the_search_index(library: Library) -> None:
    paper_id = add(library, "Untitled draft")
    library.update(
        paper_id,
        title="Plane Change Economics",
        authors=["Grace Hopper"],
        year=1999,
        notes="compare with the combined maneuver",
        tags=["Plane change", "plane change", " to read "],
    )
    paper = library.get(paper_id)
    assert paper is not None
    assert paper.title == "Plane Change Economics"
    assert paper.tags == ["plane change", "to read"]
    for text in ("economics", "hopper", "combined maneuver"):
        assert library.search(text)[1] == 1, text
    assert library.search("untitled")[1] == 0
    library.update(paper_id, clear_year=True)
    assert library.get(paper_id).year is None  # type: ignore[union-attr]
    assert library.tags() == [("plane change", 1), ("to read", 1)]


def test_delete_removes_the_paper_and_an_uploaded_pdf(library: Library, tmp_path: Path) -> None:
    upload = tmp_path / "papers" / "local" / "abc.pdf"
    upload.parent.mkdir(parents=True)
    upload.write_bytes(b"%PDF")
    downloaded = tmp_path / "raw" / "arxiv" / "def.pdf"
    downloaded.parent.mkdir(parents=True)
    downloaded.write_bytes(b"%PDF")
    a = add(library, "Uploaded", "searchable words", pdf_path="papers/local/abc.pdf")
    b = add(library, "Downloaded", pdf_path="raw/arxiv/def.pdf")
    assert library.delete(a)
    assert library.delete(b)
    assert not library.delete(a)
    assert not upload.exists()
    assert downloaded.exists()  # it belongs to the download log
    assert library.search("searchable")[1] == 0


# ---------------------------------------------------------------- BibTeX


def test_bibtex_entries_by_kind(library: Library) -> None:
    arxiv = add(
        library,
        "A Genetic Algorithm Framework for Orbital Transfers",
        authors=["Phuc Hao Do", "Tran Duc Le"],
        year=2025,
        arxiv_id="2508.03466",
        source="arxiv",
        source_url="https://arxiv.org/abs/2508.03466",
    )
    report = add(
        library,
        "Application of a lunar landing technique",
        authors=["Barker, L. K."],
        year=1964,
        ntrs_id="19650002270",
        report_number="NASA-TN-D-2520",
        source="ntrs",
    )
    article = add(
        library,
        "Simple proof of the global optimality of the Hohmann transfer",
        authors=["Yuen, C. & Co"],
        year=1992,
        venue="Journal of Guidance, Control, and Dynamics",
        doi="10.2514/3.20941",
    )
    text = export([library.get(i) for i in (arxiv, report, article)])  # type: ignore[misc]
    assert "@misc{do2025genetic," in text
    assert "  eprint = {2508.03466}" in text
    assert "  archivePrefix = {arXiv}" in text
    assert "@techreport{barker1964application," in text
    assert "  number = {NASA-TN-D-2520}" in text
    assert "@article{yuen1992simple," in text
    assert "  author = {Yuen, C. \\& Co}" in text
    assert "  journal = {Journal of Guidance, Control, and Dynamics}" in text
    assert "  title = {{Simple proof of the global optimality of the Hohmann transfer}}" in text


def test_bibtex_keys_are_unique(library: Library) -> None:
    a = add(library, "Transfers", authors=["Ada Lovelace"], year=2024)
    b = add(library, "Transfers again", authors=["Ada Lovelace"], year=2024)
    text = export([library.get(a), library.get(b)])  # type: ignore[list-item]
    assert "@misc{lovelace2024transfers," in text
    assert "@misc{lovelace2024transfersa," in text


def test_a_partly_typed_word_keeps_its_results(tmp_path: Path) -> None:
    library = Library(open_database(tmp_path), tmp_path)
    paper = add(library, "Trajectory optimization of orbiting spacecraft transfers")
    typed_words = ["optim", "optimi", "optimiz", "optimizat", "optimization", "orbiti", "orbitin"]
    for typed in [*typed_words, "spacecraft trajectory optimi", '"orbiting spacecraft" transfe']:
        hits, total = library.search(typed)
        assert total == 1, typed
        assert hits[0].paper.id == paper


def test_fts_query_offers_completions_for_the_last_word() -> None:
    assert fts_query("lunar optimi", lambda w: ["optimization", "optimize"]) == (
        '"lunar" AND ("optimi"* OR "optimization" OR "optimize")'
    )
    assert fts_query('"optimi"', lambda w: ["optimization"]) == '"optimi"'  # quoted: exact


def test_attaching_a_pdf_indexes_its_text(tmp_path: Path) -> None:
    library = Library(open_database(tmp_path), tmp_path)
    paper = library.add(PaperInput(title="Metadata only", source="arxiv", arxiv_id="2508.03466"))
    library.attach_pdf(
        paper,
        pdf_path="raw/arxiv/abc.pdf",
        pdf_sha256="abc",
        pages=3,
        text_status="extracted",
        text_source="pdf",
        body="genetic algorithm three impulse",
    )
    stored = library.get(paper)
    assert stored is not None
    assert (stored.pdf_path, stored.pages, stored.text_status) == (
        "raw/arxiv/abc.pdf",
        3,
        "extracted",
    )
    assert library.search('"three impulse"')[1] == 1


def test_ntrs_journal_and_conference_papers_get_their_bibtex_types(tmp_path: Path) -> None:
    library = Library(open_database(tmp_path), tmp_path)
    journal = library.add(
        PaperInput(
            title="Simple proof of the global optimality of the Hohmann transfer",
            source="ntrs",
            ntrs_id="19920064136",
            venue="Journal of Guidance, Control, and Dynamics",
            doc_type="Reprint (Version printed in journal)",
        )
    )
    meeting = library.add(
        PaperInput(
            title="Cassini maneuver automation",
            source="ntrs",
            ntrs_id="20060043642",
            venue="AIAA/AAS Astrodynamics Specialist Conference",
            doc_type="Conference Paper",
        )
    )
    text = export([p for p in library.all() if p.id in (journal, meeting)])
    assert "@article{" in text
    assert "journal = {Journal of Guidance, Control, and Dynamics}" in text
    assert "@inproceedings{" in text
    assert "booktitle = {AIAA/AAS Astrodynamics" in text
    assert "@techreport" not in text


def test_arxiv_title_math_is_kept(tmp_path: Path) -> None:
    library = Library(open_database(tmp_path), tmp_path)
    paper = library.add(
        PaperInput(
            title="Low-thrust transfers with $J_2$ and $\\Delta v$ limits",
            source="arxiv",
            arxiv_id="2501.00001",
        )
    )
    stored = library.get(paper)
    assert stored is not None
    assert "title = {{Low-thrust transfers with $J_2$ and $\\Delta v$ limits}}" in export([stored])
