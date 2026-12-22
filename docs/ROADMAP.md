# ORBITAL: Milestones, Dependencies and MVP

See [ARCHITECTURE.md](ARCHITECTURE.md) for the system design and
[SCIENCE.md](SCIENCE.md) for the physical model.

Sizes are relative (S < M < L), not calendar estimates.

---

## Direction

ORBITAL is an **aerospace research and analysis platform**. It is built on
public datasets, downloaded papers and local computation, with no paid AI
service ([ADR 0006](adr/0006-research-platform-without-llm.md)). Its
features, in priority order:

1. A scientific paper library: PDF extraction, metadata, search.
2. An aerospace data explorer: public datasets, Python ingestion.
3. Orbital analysis: NumPy, SciPy, Astropy.
4. Research visualizations.
5. Generated research reports (Markdown and CSV).

The workbench built in M0–M3 (validated transfer calculations, the 3D
views, the model card) is the foundation the research features build on.

## Recommended MVP

> **A local research workspace: your papers, current public orbital data,
> and analysis of that data with its assumptions stated.**

The MVP is **R0–R3 (R3a and R3b) plus a basic report** (part of R5). R4's charts grow
alongside R2 and R3; R5 completes reports once their parts exist.

| In the MVP | Later |
|---|---|
| Paper library: local PDFs, arXiv and NASA technical reports, full-text search, BibTeX | OCR of scanned PDFs; citation graphs |
| CelesTrak satellite data as dated snapshots, filterable, exportable to CSV | More datasets (JPL Horizons, space weather), scheduled ingestion |
| SGP4 propagation, ground tracks, passes, population statistics, J2 and Lambert | Conjunction screening, decay trends (need historical data) |
| Charts with table views; figures in reports | Interactive dashboards |
| A Markdown + CSV report of an analysis, with sources and assumptions | Report templates, PDF export |

---

## Milestones

### M0: Foundations (S): done
- Monorepo scaffold: `apps/web` (Next.js, pnpm), `services/api`
  (FastAPI, uv), `packages/golden`.
- Exact pins: `aerospace-mcp==0.2.0`, `fastmcp==4.2.10` (not upstream's
  locked 2.11.3, which has unpatched advisories), Next and React.
  three.js and React Three Fiber move to M2, where they are first used.
  See [ADR 0002](adr/0002-dependency-pins.md).
- `docker-compose.yml`; CI running lint, typecheck, pytest, vitest and a
  Playwright smoke test.
- Design tokens (palette, type scale, spacing), checked for contrast.
- `/health` end to end; OpenAPI → TypeScript type generation.

**Exit:** CI passes on an empty app; the web app calls the API and shows
its version.

### M1: Physics core and API (M): done
*Depends on M0.*
- `orbital.core`: Pydantic models with units and bounds; a wrapper over
  `aerospace_mcp.integrations.orbits`; our own bi-elliptic, plane-change
  and combined-maneuver code; the comparison engine; validity guards
  (SCIENCE.md §3); the `model` block on every response.
- REST endpoints (ARCHITECTURE.md §3.2), including `/v1/model-card`.
- Golden vectors from SCIENCE.md §4.2, an independent closed-form check,
  property tests.

**Exit:** every golden vector passes; each endpoint rejects out-of-range
inputs with a clear error.

### M2: 3D visualization (M): done, except the frame-rate check on real hardware
*Depends on M0. Can run in parallel with M1 once the golden vectors
exist.*
- Earth with Blue Marble textures, rotated by GMST; toggleable ECI axes;
  starfield.
- Orbit rendering from elements; satellite animation driven by a
  TypeScript Kepler solver; time controls (play/pause, ×1–×10⁴, scrub).
- Camera presets, a logarithmic depth buffer, floating origin for
  close-ups.
- A vitest parity test: TypeScript Kepler vs the golden vectors (< 1 m
  over 10 orbits).

**Exit:** ISS, GEO and Molniya presets animate correctly; parity tests
pass; 60 fps on a mid-range laptop with 10 orbits on screen.

**Status:** the presets animate and are checked end to end (Playwright);
the browser animator matches the golden propagation to 1 mm over 10
revolutions. The frame-rate target is not verified: the only measurement so
far is about 20 fps in headless Chromium with software rendering
(SwiftShader, no GPU) for 9 orbits and 27 satellites, which says nothing
about a GPU. It needs one check on real hardware.

### M3: Mission design workbench (L): done (MVP-α reached)
*Depends on M1 and M2.*
- Mission-control layout: configure panel, viewport, telemetry, timeline
  and charts.
- Transfer animation: arcs, burn markers with Δv arrows, the spacecraft
  following the transfer.
- The Δv budget panel, the comparison table, a Δv-vs-TOF trade chart and
  a Δv-vs-r_b chart for bi-elliptic transfers.
- The ⓘ assumptions badge on every result; scenario state in the URL.

**Exit (MVP-α):** a user can set up LEO 28.5° → GEO, compare Hohmann +
separate plane change, Hohmann with the plane change combined at
apoapsis, and bi-elliptic, watch each one, and read the assumptions.
The numbers match SCIENCE.md §4.2.

**Status:** met, and checked end to end in `apps/web/e2e/transfer.spec.ts`:
the default scenario at `/transfer` shows 5,406.2 m/s (separate),
4,256.0 m/s (combined, lowest Δv) and 4,401.6 m/s (bi-elliptic, r_b =
100,000 km), with Hohmann explained as not applicable. Each strategy can be
watched, its assumptions open from the ⓘ badge, and the scenario lives in
the URL. The model card is browsable at `/model`.

### M4: AI assistant: built, then archived
A Claude assistant answering through ORBITAL's tools over MCP, with an eval
set. It was tested offline but never run live, and was removed when the
platform's direction changed ([ADR 0006](adr/0006-research-platform-without-llm.md)).
The code is at commit `9f6347e`.

### R0: Research foundations (M): done
*Depends on M3.*
- The AI layer removed (archived at `9f6347e`); docs and decisions updated.
- Local storage: one SQLite database in the data directory
  (`ORBITAL_DATA_DIR`), with ordered migrations; FTS5 full-text search is
  checked to be available.
- A download layer (`orbital.ingest`) that enforces each source's published
  rules (arXiv, CelesTrak, NTRS): HTTPS on the source's hosts only, local
  copies within the freshness window, no retry of statuses the source says
  not to retry, pauses after server errors and after too many errors, and
  pacing between requests. Every outcome goes into the download log with
  source, time, status, size, SHA-256 and license. The rules are read from
  the log, so they survive restarts.
- The `orbital` command (`db status|migrate`, `ingest sources|fetch|log`).
- `GET /v1/sources`, `GET /v1/fetches`; storage status in `/health`.
- `/library` (empty state) and `/data` (sources, their rules, the download log).

**Exit:** CI passes; the Library and Data pages work on an empty database.
**Status:** met. A real CelesTrak request was downloaded once, served
locally the second time, and logged with its checksum.

### R1: Paper library (M): done
*Depends on R0.*
- Import local PDFs (files or folders, or uploads in the UI): text with
  pypdf (BSD license; PyMuPDF is AGPL and stays out). Title, authors and
  year are guessed from the PDF in a documented order and can be edited.
  PDFs without a text layer are flagged; OCR is outside the MVP.
- Search and import from arXiv (Atom API) and NASA NTRS (citations API),
  within their rules, through the R0 download layer. Metadata comes from
  the source's record; NTRS full text from NASA's text file where there is
  one. DOIs are recorded, not resolved (no Crossref source).
- Duplicate detection by DOI, arXiv id, NTRS id or PDF checksum, before any
  download.
- Full-text search (SQLite FTS5, BM25 ranking, highlighted snippets) with
  filters (year, author, source, tag); tags, notes and metadata edits;
  BibTeX export of one paper, a selection or a filtered set.
- The licensing rules hold: arXiv PDFs stay local and are served only to
  the local user (`ORBITAL_SERVE_PDFS=0` turns that off); NTRS copyright
  status is stored and shown per record.
- `orbital library` commands; `/v1/library/*` endpoints; the Library page.
  Decisions in [ADR 0008](adr/0008-paper-library.md).

**Exit:** 50 papers imported from all three routes; phrase searches find
the right papers; metadata matches the sources.
**Status:** met (2026-12-20). 50 real papers: 20 from arXiv with PDFs, 20
from NTRS (6 with full text and PDF, 14 abstract-only records) and 10 local
PDFs, with every request inside the sources' rules. Metadata matched the
source records for all 40 source imports. Random title phrases found the
right paper in the top three for 50/50 papers, and full-text phrases for
35/35. The check exposed junk metadata in real PDFs (template titles,
account names as authors, scan dates as years), so local-PDF guessing was
reworked. All 10 local titles now come from the paper's title text or its
file name, none from junk metadata, and no scan date is taken for a year.

### R2: Data explorer (M): done
*Depends on R0.*
- CelesTrak's groups (46, from its own index) as OMM CSV, kept as dated
  snapshots, one per distinct download; each element set traces to its
  download (TLE cannot represent catalog numbers above 99999).
- Derived mean perigee and apogee heights, period and orbit regime, from
  the `sgp4` library's own initialization of each element set (SCIENCE.md
  §5).
- A table explorer on the Data page: filter by regime, inclination, mean
  heights, data age and name or id; sort on any column; page; CSV export
  that carries the provenance of every row.
- Scheduled refresh of the groups the user tracks, inside CelesTrak's
  2-hour cycle: a thread in the API (`ORBITAL_AUTO_REFRESH`), or
  `orbital data refresh` from cron. Decisions in
  [ADR 0009](adr/0009-satellite-catalog.md).

**Exit:** the active-satellite catalog is browsable and exportable, and
every row traces to a logged download.
**Status:** met (2026-12-20). One download of the active group (16,954
objects) became a snapshot; the export's 16,954 rows all name that
download, whose file checksum matches. Mean heights agree with CelesTrak's
own SATCAT to a median of 2 km (ISS, GPS and GOES-16 within 1 km).

### R3a: Orbital analysis, SGP4 core (M): done
*Depends on R2 for data.* R3 was split in two (ADR 0010).
- SGP4 propagation of catalog element sets (the `sgp4` library), checked
  against its official verification vectors through ORBITAL's own path.
- Astropy for time scales and frames (TEME → ITRS/GCRS), with the IERS
  Earth orientation data bundled for offline use (no background downloads).
- Ground tracks and passes over a ground station; a satellite page linked
  from the catalog; `orbital analysis where|passes|validate-iss`.
- NASA's ISS ephemeris as a source, the independent reference.

**Exit:** propagation matches the SGP4 verification vectors; the ISS's
position agrees with an independent reference to the accuracy SGP4 claims.
**Status:** met (2026-12-20). 710 verification states of 32 satellites
within 1.2 cm; Vallado's frame example within 0.29 m (ITRF) and 4 mm
(GCRF); the ISS within 0.5–0.7 km RMS of NASA's ephemeris near the element
set's epoch, growing a few kilometres a day along the track (SCIENCE.md
§6.1).

### R3b: Orbital analysis, the rest (M): done
*Depends on R3a.* Decided in ADR 0011.
- Real satellites in the 3D view, labeled with their model (SGP4) and data
  age, drawn from positions the backend computes (sampled SGP4, interpolated
  in the browser).
- Population statistics (altitude, inclination, regimes) for a snapshot.
- From the old M5: J2 drift, Lambert, the rocket equation.

**Exit:** a chosen set of catalog satellites flies in the 3D view at the
positions the satellite pages report; the population statistics match the
catalog's counts.
**Status:** met (2026-12-21). Eight real satellites (ISS, HST, Tianhe, a GPS
satellite, a geostationary one, a Molniya-type orbit, THEMIS E and MMS 3)
agree with their satellite pages to the displayed digits at 32 times over
56 hours; the browser's interpolation stays within 5.2 m of SGP4 and its
ground positions within 55 m of Astropy's. On the 16,954-object snapshot,
the statistics equal the table's counts in nine filtered views
(SCIENCE.md §6.2, §7).

### R4: Research visualizations (M): done
*Grows alongside R2 and R3.* Decided in ADR 0012.
- Scatter, histogram and time-series charts in the existing chart system
  (validated palette, a table view for every chart).
- Figures for reports drawn with Matplotlib in the same palette.

**Exit:** every R2 and R3 view has its chart and table, and its figure export.
**Status:** met (2026-12-21). The catalog's objects (a scatter of
inclination against mean altitude), its population (regimes, inclination,
mean altitude), a satellite's ground track and height over time, its passes,
its J2 rates and a Lambert sweep each have a chart, a table and a figure
endpoint; the ISS check draws its figure from the command line. On the
16,954-object snapshot, 81 figures of eight real satellites and the
population render in 155 ms (median) and are byte-identical when asked
again; the scatter counts what the table counts in four filtered views, and
each figure carries the numbers its endpoint serves (tests/test_figures.py).

### R5: Research reports (M): done
*Depends on R1–R4.* Decided in ADR 0013.
- A report bundle: inputs, data snapshots with their download times,
  results, figures, assumptions and citations from the library, as Markdown
  plus CSV.
- Generated from the UI or the `orbital` command; reproducible from its
  recorded inputs.

**Exit:** a report regenerated from its inputs is identical.
**Status:** met (2026-12-21). Twelve reports from the 16,954-object snapshot
(eight real satellites, and the active group whole, fresh low orbits,
inclinations 96–100° and Starlink) were each made again in a new process
with an empty database: every file identical. So is one downloaded from the
app in a browser. A test repeats it with the catalog and the cited paper
deleted and the clock three years on.

### R6: hardening and deployment (done, but for one check)
- A private server for one user: HTTPS, a login, backups and a restore
  ([ADR 0014](adr/0014-private-server-deployment.md),
  [guide](DEPLOYMENT.md)).
- Accessibility: every page is scanned with axe (WCAG 2.2 A and AA) in CI,
  fits a 360 px phone, and has a skip link.
- Script budgets for each page, and a content policy, checked in CI.
- **Open:** the frame-rate check on real hardware (from M2). It needs a
  computer with a GPU; this has only run on software rendering.

---

## Dependency graph

```mermaid
graph LR
  M3[M0–M3 Workbench] --> R0[R0 Research foundations]
  R0 --> R1[R1 Paper library]
  R0 --> R2[R2 Data explorer]
  R2 --> R3[R3a SGP4 core]
  R3 --> R3b[R3b 3D, statistics, J2/Lambert]
  R2 -.-> R4[R4 Visualizations]
  R3 -.-> R4
  R3b -.-> R4
  R1 --> R5[R5 Reports]
  R3 --> R5
  R4 --> R5
  R3b --> MVP((MVP: R0–R3b + basic report))
  R1 --> MVP
```

External dependencies:

| Dependency | Needed by | Note |
|---|---|---|
| `aerospace-mcp` 0.2.0 (PyPI wheels) | M1 | Alpha; pinned and wrapped behind an adapter |
| `fastmcp` 4.2.10 | M1 (pin) | Installed by aerospace-mcp; pinned past its vulnerable 2.x line |
| NASA Blue Marble textures | M2 | Public domain; bundled, downsized |
| arXiv API | R1 | One request every 3 s, one connection; metadata CC0; PDFs for personal research use only |
| NASA NTRS API | R1 | Public; copyright status per record; cite NASA STI |
| CelesTrak GP data | R2 | One download per 2-hour update (enforced); OMM CSV; SGP4 |
| `pypdf` 7.4 | R1 | BSD; text and metadata extraction |
| `sgp4` 2.27 | R2, R3 | MIT; Vallado's SGP4 implementation, pinned exactly |
| `astropy` 8.0.3 (+ `astropy-iers-data`) | R3a | BSD; frames and time scales; IERS data bundled, locked |
| NASA ISS trajectory data | R3a | Public domain; the independent check of SGP4 |
| `matplotlib` 3.11.2 | R4 | PSF-style license; report figures, pinned exactly (a new version changes the files) |
| Natural Earth 1:110m land | R4 | Public domain; bundled for the ground-track figure |

---

## Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Breaking a source's usage rules | ORBITAL's address gets blocked (CelesTrak firewalls after 50 errors in 2 h) | Rules enforced in one place (`orbital.ingest`), read from the download log; tests per rule |
| Redistributing what may only be used privately | License violation | arXiv PDFs stay local; copyright status stored per NTRS record; a public mode would serve metadata and links only |
| Real data read through an idealized model | Wrong conclusions | Every result names its model (two-body, SGP4) and its data's age; GP data goes only to SGP4 |
| Old GP data | Positions off by kilometers per day of age | The data's age is shown everywhere it is used |
| The browser animator and the backend physics drift apart | Animation disagrees with the numbers | Shared golden vectors; parity test in CI |
| A chart and its report figure disagree | A report shows other numbers than the app | Both drawn from the same endpoint's result; tests check each figure carries the served numbers; one palette file checked by both suites |
| aerospace-mcp churn (alpha, single maintainer) | Upgrades break things | Exact pins, an adapter layer, our own known-answer tests, upgrade gate |
| PDFs without text, odd layouts | Missing or wrong search text | Flag PDFs without a text layer; keep extraction quality visible per paper |
| Storage growth (PDFs, snapshots) | Disk fills | Content-addressed files (no duplicates); the data directory is the user's to place |

---

## Decisions

1. **No LLM layer: decided** ([ADR 0006](adr/0006-research-platform-without-llm.md)).
2. **MVP scope.** R0–R3 plus a basic report, as above.
3. **Deployment: private, for one user**, on their own server (ADR 0014).
   A public site is not planned.
