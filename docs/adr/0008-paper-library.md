# 0008: The paper library: local extraction, imports on request, licensing kept

- Status: accepted (2026-12-20)
- Applies from: milestone R1
- Amends: [0007](0007-local-storage-and-source-rules.md) ("the API only reads")

## Context

R1 builds the first research feature: a library of papers from three routes,
local PDFs, arXiv and NASA's Technical Reports Server (NTRS), with
full-text search. The decisions that constrain it:

- **Licenses.** arXiv's metadata is CC0, but its PDFs are licensed for
  personal research use and are not to be redistributed. NTRS gives a
  copyright status per record (`GOV_PUBLIC_USE_PERMITTED`, or a third party's
  copyright) and asks that NASA STI be cited. PyMuPDF, the strongest Python PDF
  library, is AGPL.
- **Source rules** are already enforced in one place (ADR 0007), but that
  record said downloads run only from the `orbital` command. Searching arXiv
  from a page needs the API to download.
- **Real PDFs** are messy. In the R1 exit check, ten local PDFs had metadata
  titles such as "Proceedings Template - WORD", "General Disclaimer" (NASA's
  cover notice on scanned reports) and file names. Their authors were account
  names ("NASA_CASI"), and the creation dates of scanned 1960s reports fell
  in 2009–2012.

## Decision

- **Extraction is local, with pypdf** (BSD). No OCR: a PDF whose text averages
  fewer than 40 visible characters a page is marked as having no text layer.
- **Metadata from a source wins.** Papers imported from arXiv or NTRS take
  title, authors, year, identifiers and license from the source's record, and
  the R1 exit check matched them for all 40. For a local PDF, title, authors
  and year are best guesses, made in a documented order and editable in the
  UI. The order is in `orbital/library/pdf.py`: metadata only where it reads
  like a title or a person, then the largest text on the title page, then the
  file name. Years come from arXiv's stamp or a date on the title page, and
  from the creation date only when an authoring tool (LaTeX, Word) made the
  file. A missing year beats a scan date.
- **Identifiers belong to the paper.** The arXiv id comes from metadata or
  arXiv's stamp line, and the DOI from metadata or the first page. Ids
  quoted in references never count. DOIs are recorded but not resolved, since
  there is no Crossref source.
- **One paper per identity.** DOI, arXiv id, NTRS id and PDF checksum are
  each unique, and an import that matches one returns the existing paper.
  The check runs before any download, so importing a paper twice costs no
  request.
- **Search is SQLite FTS5**, with BM25 weights of title 10, authors 5,
  abstract 3, body 1 and notes 2, the porter stemmer and diacritics folded.
  User input is always quoted before it reaches FTS5, so it cannot use (or
  break) the query syntax. Hyphenated words become phrases, and the last
  word gets a prefix match.
- **The API downloads only on an explicit request** (amends 0007). The
  library's search and import endpoints reach arXiv or NTRS when the user
  submits a search or presses Add. They go through
  `orbital.ingest.Downloader` like the command does, with one lock per
  source in the process. The search form sends its query on submit, not
  while typing, and no page downloads because it opened. A query repeated
  within a day, a refetch included, is answered from the download cache, so
  arXiv sees the same query at most once a day.
- **Licenses travel with the paper.** Each paper stores its license and,
  from NTRS, its copyright status, and the UI shows both. arXiv PDFs stay in
  the data directory and are served only to the local user. For a shared
  deployment, `ORBITAL_SERVE_PDFS=0` turns PDF serving off, leaving metadata
  and links. From NTRS the full text comes from NASA's text file when there
  is one, because NASA's OCR of scanned reports beats having none.

## Consequences

- A local PDF can come in with a wrong title, no authors or no year. The
  detail panel shows these fields and edits them. Imports through arXiv or
  NTRS give exact metadata, which makes them the recommended route.
- Scanned reports without a text layer are found only by their metadata
  until OCR is added (outside the MVP).
- If the API and the `orbital` command download from one source at the same
  moment, the two processes could both pass the pacing check. The margin is
  wide (arXiv's interval is 3 s, and a click is one request), but a shared
  deployment would need a lock across processes.
