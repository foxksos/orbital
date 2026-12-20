# 0007: Local SQLite storage, and source rules enforced from the download log

- Status: accepted (2026-12-20); amended by [0008](0008-paper-library.md), which lets
  the API download on an explicit request from the user
- Applies from: milestone R0

## Context

The research features need persistent storage (papers, dataset snapshots,
reports) and downloads from public sources whose usage rules are strict.

- **CelesTrak** enforces one download per 2-hour update with HTTP 403, asks
  clients to stop after 301, 403 or 404 and to pause 15 minutes after 500 or
  503, and firewalls an address after 50 such errors in 2 hours.
- **arXiv** allows one request every 3 seconds on one connection, asks for
  the same query at most once a day, and allows its PDFs for personal
  research use only (metadata is CC0).
- **NASA NTRS** publishes no rate limit; copyright status varies per
  document and is in each record's metadata.

## Decision

- **One data directory** (`ORBITAL_DATA_DIR`) with a **SQLite** database and
  content-addressed files. SQLite means one file and no server, and its
  FTS5 extension provides the library's full-text search. Migrations are
  append-only SQL scripts, counted by `PRAGMA user_version`, and each runs in
  its own transaction.
- **One download path**, `orbital.ingest.Downloader`. Each source's rules
  are a `SourcePolicy` that quotes the published rule beside each value,
  and the downloader checks them before every request, so ingestion code
  written later (R1, R2) cannot break a rule by accident.
- **The download log is the state.** Every outcome, refusals and local
  copies included, is a row with source, URL, time, status, size, SHA-256
  and license. Freshness, stops, pauses and pacing are read back from it, so
  they survive restarts and there is no second store to keep consistent.
- **Downloads are explicit.** They run from the `orbital` command (or a
  schedule), never because a page opened; the API only reads.

## Consequences

- Provenance comes for free: any file can be traced to the request that
  produced it, and the Data page shows the log.
- Single writer: two ingestion processes running at once could both pass
  the pacing check. ORBITAL runs ingestion from one process, and the
  CelesTrak limits leave a wide margin (ORBITAL stops at 10 errors, not 50).
- A public deployment would need a mode that serves metadata and links
  instead of downloaded files (arXiv's terms), and a server database if
  several processes write.
