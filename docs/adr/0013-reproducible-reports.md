# 0013: Research reports carry their own inputs, and are always built from them

- Status: accepted (2026-12-21)
- Applies from: milestone R5

## Context

R5 asks for a bundle of Markdown and CSV with inputs, data provenance,
results, figures, assumptions and citations, made from the UI or the
`orbital` command. Its exit criterion: a report regenerated from its inputs
is identical.

What a report is made from does not stay put. Each CelesTrak group keeps its
newest 12 snapshots, about a day for a tracked group (ADR 0009). Papers in
the library can be edited or removed. "Now" moves, and with it an element
set's age and every filter on it. A report that recorded only a snapshot
number could not be made again two days later.

## Decision

- **The bundle holds its inputs, not references to them.** `inputs/` has what
  was asked with nothing left to default (`report.json`), the element sets
  exactly as used (`element-sets.csv`, floats as their shortest exact
  decimal), the download each came from (time, address, SHA-256, license)
  and the bibliographic record of each cited paper.
- **One way to build.** `freeze` reads the database and records; `build`
  turns the recorded inputs into files. A first report and a regenerated one
  are the same `build` call, so there is no second path to drift.
- **`build` asks the API's own functions**, over a private in-memory database
  holding only the recorded inputs under their original numbers. A report
  shows what the app shows, and cannot reach the live database, the network
  or the clock: the report's time is an input, to the second.
- **Checking is a command.** `orbital report check` makes a report again and
  compares every byte. `manifest.json` holds each file's checksum and the
  software versions, so the command can say whether a file was edited or the
  software differs. Files the user adds to the folder are not a failure.
- **The API keeps nothing.** `POST /v1/reports` answers with the zip. The user
  decides where their reports live.
- **Private things stay out**: notes and tags on papers are never copied. A
  ground station's coordinates are in the report, and the form says so.
- **Text from outside is escaped** for Markdown and HTML (titles, authors,
  object names, licenses). The user's own notes go in as written. A bundle is
  read into memory by name and never unpacked, so paths in it are not trusted.

## Consequences

- Reports work on another machine with an empty database. A satellite's is
  about 150 kB zipped; the whole active catalog's 1.7 MB.
- "Identical" holds for the same software. Another version of Matplotlib,
  Astropy, its Earth orientation data or NumPy, or another processor type,
  may change digits or drawing; `check` names the versions that differ.
- `inputs/` has a format number. A change to its layout needs a new number and
  a reader for the old one.
- A change to the report's text or figures changes what old inputs give. The
  version of ORBITAL in the manifest must then change too, or `check` cannot
  say why.
- Reports cover one satellite or one population. The ISS check and the M3
  transfer workbench are not in them.
