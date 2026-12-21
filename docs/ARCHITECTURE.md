# ORBITAL: Architecture

Status: **M0–M3 and R0–R5 built**. Companion documents:
[ROADMAP.md](ROADMAP.md) (milestones, dependencies, MVP) and
[SCIENCE.md](SCIENCE.md) (physical model, assumptions, validation).

ORBITAL is an aerospace research and analysis platform. It combines a
library of scientific papers, public aerospace data downloaded within each
source's rules, validated orbital calculations, a 3D view of Earth and its
orbits, and generated reports. Everything runs locally, on public data and
local computation, with no paid AI service
([ADR 0006](adr/0006-research-platform-without-llm.md)).

Sections 1–3 began as the M0 proposal; §4–§5 describe the research
foundations (R0) and the archived assistant (M4).

---

## 1. Reference analysis: `cheesejaguar/aerospace-mcp`

Analyzed at commit `b2f7d92` (v0.2.0, 2026-12-11), MIT license. I read the
source and also installed the published wheel (`aerospace-mcp==0.2.0`) and
ran its functions (see §1.3).

### 1.1 What it is

| Layer | Contents |
|---|---|
| Native core (`rust/`, PyO3 + maturin) | Kepler solver, elements ↔ state vector, fixed-step RK4 propagation with J2, ground track, Hohmann, Lambert (Izzo 2015, multi-rev), rocket 3-DOF, optimizers. Prebuilt wheels, so no Rust toolchain needed. |
| Python integrations (`aerospace_mcp/integrations/`) | Typed wrappers over the core: `orbits.py` (1,570 lines), `frames.py`, `atmosphere.py`, `rockets.py`, `trajopt.py`, plus aviation modules (aero, propellers, GNC). |
| Tool layer (`aerospace_mcp/tools/`) | 49 functions, each returning a **JSON string**. `registry.py` is the single source of truth, and `tool_search.py` adds keyword discovery for deferred tool loading. |
| MCP server (`fastmcp_server.py`) | `FastMCP("aerospace-mcp")` registers every tool. Its CLI starts stdio or SSE. |
| HTTP app (`http_app.py`) | FastAPI with `/health`, `/airports/by_city` and `/plan` (flight planning only), plus rate limiting and body-size limits. |
| LLM "agent tools" | Optional, via LiteLLM/OpenAI (`LLM_TOOLS_ENABLED`). |

Orbital-mechanics capabilities that matter to ORBITAL:
`elements_to_state_vector`, `state_vector_to_elements`, `propagate_orbit_j2`,
`calculate_ground_track`, `hohmann_transfer`, `orbital_rendezvous_planning`,
`lambert_problem_solver`, `porkchop_plot_analysis` (uses JPL approximate
planetary elements, valid 1800–2050), `transform_frames`,
`geodetic_to_ecef`/`ecef_to_geodetic`, `get_atmosphere_profile` and
`convert_units`: 13 of the 49 tools.

### 1.2 Strengths to adopt

- **Sourced constants.** μ⊕ = 3.986004418×10¹⁴ m³/s² (IERS 2010),
  R⊕ = 6,378,137 m (WGS-84), J2 = 1.08262668×10⁻³ (EGM-96), with the
  sources written next to the values. ORBITAL uses the same constants, so
  its UI numbers and its AI numbers agree.
- **Known-answer testing culture**: equation-audit tests, native/Python
  parity tests, schema-contract tests. ORBITAL keeps the same approach
  (see SCIENCE.md §4).
- **Fast**: in the installed wheel, J2 propagation of one day at a 30 s
  step (2,881 states) took about 5 ms. That is fast enough to recompute
  while the user drags a slider.
- **A single tool registry**, so the MCP server, the CLI and search
  metadata cannot drift apart.
- **An explicit safety disclaimer.** ORBITAL should carry a similar one.

### 1.3 Verification I ran (installed wheel, Python 3.13)

| Check | Result |
|---|---|
| Hohmann LEO 300 km → GEO, against an independent closed form | Δv₁ 2425.730, Δv₂ 1466.824, total **3892.554 m/s**, TOF 5.2750 h. Agrees to about 5×10⁻¹³ m/s. |
| Hohmann 420 km → 800 km | total 205.400 m/s, TOF 0.8075 h. Exact agreement. |
| ISS-like orbit (420 km, i = 51.64°): period | 92.97 min |
| J2 nodal regression over 1 day, propagated vs secular theory | −4.961° vs −4.947°. The 0.3% gap is expected, because osculating and mean elements differ. |
| In-process MCP (`fastmcp.Client(mcp)`) | 49 tools listed. Calls work over the protocol. |
| Error path: `hohmann_transfer(r1_m=-1, …)` over MCP | Returns `is_error: false` with the plain-text body `"Hohmann transfer error: orbit radii must be > 0"`. |

### 1.4 Gaps and limitations for ORBITAL's purposes

1. **The orbital features have no HTTP API.** The REST app only does
   flight planning, so ORBITAL's backend imports
   `aerospace_mcp.integrations.orbits` directly for its own endpoints.
2. **Errors look like successes over MCP** (shown above). Results are JSON
   as text, not structured content. ORBITAL's MCP adapter has to parse
   every result, flag non-JSON as an error, and validate it against a
   schema.
3. **Input schemas are loose.** For example, `r1_m` is just a `number`
   with no minimum and no physical bounds. ORBITAL puts Pydantic models
   with bounds and units in front of every call.
4. **Missing maneuvers**: no bi-elliptic transfer, no standalone or
   combined plane change (rendezvous applies the plane change as a
   separate burn), and no general elliptical-orbit transfers. ORBITAL adds
   these in its own `orbital_core`.
5. **Simplified geometry and time**: the ground track uses a spherical
   Earth, geocentric latitude, and altitude above the equatorial radius.
   Frames rotate with IAU-1982 GMST, with no precession, nutation or polar
   motion. Ephemerides use UTC as the dynamical time scale. That is
   acceptable for teaching, but it must be disclosed (SCIENCE.md).
6. **Perturbations are J2 only**: no drag, solar radiation pressure or
   third body. The integrator is fixed-step RK4. Propagation is capped at
   100,001 states.
7. **The tool surface is mostly aviation.** The other 36 of the 49 tools
   cover airports, aircraft performance, propellers, takeoff and landing,
   GNC, rocketry and optimizers, LLM helpers, and discovery. Apart from
   rocketry, which may matter later, they are off-topic for ORBITAL. Exposing them all to Claude would waste context and invite
   off-topic calls, so ORBITAL allows a short list of tools.
8. **Dependency risk.** The project is alpha (v0.2.0, released six days
   before this analysis), the install is about 300 MB, and `fastmcp` is
   unpinned (`>=2.11.3`, locked at 2.11.3 upstream). A fresh install
   resolves `fastmcp` 4.2.10, which renames client fields between major
   versions: my bridge check hit the deprecation of `Tool.inputSchema` in
   favor of `input_schema`.
   ORBITAL pins exact versions and keeps an adapter layer, so the backend
   could be replaced.
9. **Two naming traps found while building M1.** `hohmann_transfer`
   returns *signed* Δv (negative for each burn of a descending transfer),
   and `calculate_orbit_properties` names apsis **altitudes**
   `apoapsis_m`/`periapsis_m`, returning a negative periapsis without
   complaint when the orbit dips below the surface. ORBITAL reports
   magnitudes, computes radii itself, and pins both behaviors in
   `tests/test_dependency_gate.py`.
10. **Its LLM features use OpenAI/LiteLLM.** ORBITAL does not use them; it
   calls Claude directly.

**Conclusion:** use aerospace-mcp as a **pinned computational dependency
and MCP server**, behind an ORBITAL adapter. Do not fork it, and do not
expose its full tool surface. (Since [ADR 0006](adr/0006-research-platform-without-llm.md),
ORBITAL uses it only as a computational dependency, calling its Python
integrations directly.)

---

## 2. Design principles

1. **One source of numerical truth.** Every number shown as a result comes
   from the Python backend, in the UI, the CLI or a report.
   The browser does math only to animate (Kepler propagation), and that
   code is held to the same golden test values.
2. **Every result carries its assumptions.** API responses include a
   `model` block (dynamics, frame, constants, validity warnings). The UI
   shows it as a badge on each result card (SCIENCE.md §2).
3. **Everything traces to its source.** Each result traces to code, each
   dataset to a logged download (source, time, license, checksum), and each
   cited fact to a paper in the library.
4. **Honest precision.** Show Δv to 0.1 m/s and times to the second, with
   units, never `2425.729908946305`.
5. **Small, typed contracts.** The backend's OpenAPI schema generates the
   TypeScript types.

---

## 3. System architecture

```mermaid
graph LR
  subgraph Browser["Browser: Next.js + TypeScript"]
    UI[Mission-control UI<br/>panels, forms, readouts]
    V3D[3D viewport<br/>React Three Fiber]
    CH[Charts<br/>time series, Δv budgets]
    KEP[Kepler animator<br/>TS, visual only]
    RES[Library and Data pages]
  end

  subgraph API["Backend: FastAPI (Python 3.12)"]
    REST[REST API<br/>/orbits /maneuvers /sources /fetches]
    CORE[orbital.core<br/>validation, assumptions,<br/>bi-elliptic, plane change, compare]
    LIB[(aerospace_mcp.integrations<br/>Rust core)]
    INGEST[orbital.ingest<br/>source rules, download log]
    DB[(SQLite + files<br/>ORBITAL_DATA_DIR)]
  end

  CLI[orbital command<br/>db, ingest]
  SRC[(Public sources<br/>arXiv, CelesTrak, NTRS)]

  UI -->|typed fetch| REST
  RES -->|typed fetch| REST
  REST --> CORE --> LIB
  REST -->|read| DB
  CLI --> INGEST
  INGEST -->|HTTPS, within each source's rules| SRC
  INGEST --> DB
  KEP --> V3D
  REST --> CH
```

### 3.1 Frontend (`apps/web`)

| Concern | Choice | Why |
|---|---|---|
| Framework | Next.js (App Router) + TypeScript (strict) | As proposed. The workbench is client-heavy, so the 3D route is a client component. |
| 3D | three.js via **React Three Fiber**, with three.js's own add-ons for camera controls and wide lines | Declarative scene graph that matches React state. drei was left out: its dependency tree is large and the viewer needs only two add-ons ([ADR 0004](adr/0004-3d-stack.md)). |
| State | Zustand (scene and time state), TanStack Query (server data) | The time slider updates 60×/s without re-rendering the whole tree. |
| Charts | Hand-built SVG components (`src/charts/`), and canvas for thousands of dots (the R4 scatter); report figures come from the API (Matplotlib, §4.5), so no chart library is needed in the browser ([ADR 0012](adr/0012-research-visualizations.md)) | Thin marks, dashed reference lines labeled with name and value, text in text colors only, a palette checked for color-vision deficiency, a table view per chart and keyboard-reachable tooltips. |
| Types | `openapi-typescript`, generated from FastAPI's OpenAPI | Keeps the contract in sync. |
| Earth imagery | NASA Blue Marble / Black Marble textures | Public domain. |
| Fonts | IBM Plex Sans + IBM Plex Mono, self-hosted via `@fontsource` (tabular figures for numbers) | OFL license, an engineering feel, and aligned digits in readouts. |

**3D scene rules**
- Scene axes: x = ECI x (vernal equinox), y = ECI z (north, three.js
  "up"), z = −ECI y. That is a proper rotation, so handedness is kept
  (`apps/web/src/physics/frames.ts`, tested).
- One frame loop advances the clock, then places the Earth, satellites,
  floating origin and labels, so everything on screen belongs to the same
  instant. Text readouts poll the latest state five times a second instead
  of re-rendering React on every frame.
- Orbit lines come from the backend (`/v1/orbits/sample`); satellites move
  by the browser's Kepler animator. Both match the same golden vectors, so
  satellites stay on their drawn orbits.
- Lighting comes from a light at the camera, so shading never suggests a day
  side: the Sun's direction is not modeled yet.
- Scene units: **1 unit = 1,000 km**, which keeps coordinates in a
  comfortable range for camera near/far planes. Physics stays in SI on the
  backend. A logarithmic depth buffer covers LEO-to-lunar ranges. Float32
  resolves only about 4 m at GEO distance, so close-up views of a
  satellite use camera-relative (floating-origin) positions.
- The scene is inertial (ECI). The Earth mesh rotates by GMST(t), so
  ground features line up with the backend's ground tracks.
- Orbits are drawn from sampled positions, with adaptive sampling (denser
  near periapsis). Satellites are instanced meshes, and burns are arrow
  glyphs scaled by Δv.
- Time control: play/pause, rates from ×1 to ×10⁴, and scrubbing. Kepler
  propagation runs in the browser (closed form, fast); J2 trajectories
  come precomputed from the backend.

**Pages (as built):** `/` explores illustrative orbits (M2); `/transfer`
is the mission workbench (M3): scenario inputs, the 3D transfer, a
comparison of strategies with Δv budgets and live telemetry, and the
trade-off charts; `/model` renders `GET /v1/model-card`; `/status` is the
systems check. During a transfer the spacecraft rides each coast arc's
orbital elements from the API with the Kepler animator, then stays on the
target orbit after arrival (`src/transfer/trajectory.ts`, tested for
continuity at every burn).

### 3.2 Backend (`services/api`)

```
services/api/
  src/orbital/
    core/        # physics domain: wraps aerospace-mcp, adds maneuvers, assumptions
      constants.py   # re-exports aerospace-mcp constants (single source) + limits
      kepler.py      # conic geometry, anomalies, drawing samples
      maneuvers.py   # hohmann (delegated), bi_elliptic, plane changes
      validity.py    # guards: perigee > 100 km, inside Earth SOI, notices
      model_card.py  # assumptions and limits (single source for /v1/model-card)
      models.py      # Pydantic I/O with units and bounds
      service.py     # request -> response: guards, physics, trajectories, comparison
    api/         # FastAPI routers (thin): v1 physics, library, catalog, analysis, sources and download log, health
    storage/     # the SQLite database, data directory, migrations
    ingest/      # source rules (sources.py) and the download layer (downloader.py)
    library/     # the paper library (R1)
      pdf.py         # text and metadata from a PDF (pypdf)
      store.py       # papers, duplicates, FTS5 search, tags, notes
      sources.py     # arXiv Atom and NTRS JSON: URLs and parsers
      importers.py   # local PDF, arXiv and NTRS imports
      bibtex.py      # BibTeX export
      cli.py         # `orbital library ...`
    catalog/     # the satellite catalog (R2)
      gp.py          # OMM CSV parsing; SGP4-derived heights, period, regime
      groups.py      # CelesTrak's groups, from its own index
      store.py       # snapshots, element sets, filters, retention, CSV export
      refresh.py     # downloads within CelesTrak's rules; the scheduler thread
      cli.py         # `orbital data ...`
    analysis/    # real satellites (R3a)
      propagation.py # SGP4 (the sgp4 library) from stored element sets
      frames.py      # TEME → ITRS/GCRS (Astropy, bundled IERS data), geodetic, look angles
      passes.py      # ground tracks; passes over a ground station
      oem.py         # CCSDS OEM reader (NASA's ISS ephemeris)
      validation.py  # SGP4 against an ephemeris, in radial/in-track/cross-track
      cli.py         # `orbital analysis ...`
    cli.py       # the `orbital` command
  tests/
```

Endpoints (all SI internally; the UI converts for display):

| Method | Path | Purpose |
|---|---|---|
| POST | `/v1/orbits/properties` | Elements → period, apsides, energy, velocities |
| POST | `/v1/orbits/sample` | Elements → sampled ECI positions for drawing (two-body) |
| POST | `/v1/maneuvers/hohmann` | Circular → circular coplanar transfer |
| POST | `/v1/maneuvers/bi-elliptic` | Three-burn transfer for a given r_b |
| POST | `/v1/maneuvers/bi-elliptic/sweep` | Δv and flight time across r_b, from the larger radius to Earth's SOI (data for the trade chart) |
| POST | `/v1/maneuvers/plane-change` | Pure or combined with a transfer burn |
| POST | `/v1/maneuvers/compare` | Several strategies → table + trajectories + Δv/TOF trade data |
| GET | `/v1/model-card` | Constants, assumptions and validity limits |
| GET | `/v1/sources` | Public data sources, their rules and current state (R0) |
| GET | `/v1/fetches` | The download log, newest first (R0) |
| GET | `/v1/library/papers` | Full-text search with filters (year, source, tag, author), paged; snippets (R1) |
| GET | `/v1/library/stats` | Counts by source, year range, tags |
| GET, PATCH, DELETE | `/v1/library/papers/{id}` | One paper; edit title, authors, year, DOI, venue, tags, notes; remove |
| GET | `/v1/library/papers/{id}/pdf` | The stored PDF, to the local user (off with `ORBITAL_SERVE_PDFS=0`) |
| GET | `/v1/library/export.bib` | BibTeX for chosen papers or a filtered set |
| POST | `/v1/library/import/pdf` | Upload a PDF (raw body sent as `application/pdf`, up to 200 MB) |
| GET | `/v1/library/arxiv/search`, `/v1/library/ntrs/search` | Search a source (downloads, within its rules) |
| POST | `/v1/library/import/arxiv`, `/v1/library/import/ntrs` | Import one record, with its PDF if asked |
| GET | `/v1/data/groups` | CelesTrak groups: newest snapshot, tracking, when the next download is allowed (R2) |
| POST | `/v1/data/groups/{group}/refresh` | Download a group now, within CelesTrak's rules |
| PUT | `/v1/data/groups/{group}/tracking` | Refresh a group on schedule, or stop |
| GET | `/v1/data/satellites` | A snapshot's element sets, filtered (regime, inclination, heights, data age, name or id), sorted, paged |
| GET | `/v1/data/satellites.csv` | The same, as CSV with the provenance of every row |
| GET | `/v1/data/snapshots` | Snapshots kept, newest first |
| GET | `/v1/analysis/satellites/{norad_id}/state` | Where a catalog satellite is (default: now): TEME, GCRS, geodetic, with its element set and model (R3a) |
| GET | `/v1/analysis/satellites/{norad_id}/track` | Its ground track over a time window |
| GET | `/v1/analysis/satellites/{norad_id}/passes` | Its passes over a ground station (rise, highest point, set, azimuths, range) |

Every maneuver response has this shape:

```jsonc
{
  "result": {
    "strategy": "hohmann",
    "delta_v_total_ms": 3892.554, "time_of_flight_s": 18990.13,
    "burns": [{ "role": "departure", "delta_v_ms": 2425.73, "position_m": [...], "delta_v_vector_ms": [...], ... }, ...],
    "coasts": [{ "start_time_s": 0, "duration_s": 18990.13, "elements": { ... } }]
  },
  "trajectory": { "frame": "ECI", "initial_orbit": {...}, "target_orbit": {...}, "transfer_arcs": [{ "t_s": [...], "positions_m": [...] }] },
  "model": {
    "dynamics": "two-body, impulsive burns",
    "central_body": { "name": "Earth", "mu_m3s2": 3.986004418e14, "radius_m": 6378137.0 },
    "assumptions": ["Two-body: Earth is a point mass.", "Impulsive burns: ...", ...],
    "notices": [{ "code": "moon_ignored", "severity": "warning", "message": "..." }]
  }
}
```

Errors, whether a malformed request or a physical limit, are HTTP 422 in
FastAPI's validation-error shape: `{"detail": [{"type", "loc", "msg"}]}`,
where `type` is a stable code such as `outside_earth_soi` and `loc` names
the field. In a comparison, a strategy that cannot be computed carries its
own `error` while the others still return results.

---

## 4. Storage and ingestion (R0)

Decided in [ADR 0007](adr/0007-local-storage-and-source-rules.md).

**Storage.** Everything ORBITAL keeps lives in one data directory
(`ORBITAL_DATA_DIR`, default `./data`, gitignored; a named volume in the
containers). It holds a SQLite database, `orbital.db`, and the downloaded
files under `raw/<source>/<sha256>.<ext>`, stored once per checksum and
written atomically. Migrations are SQL scripts applied in order.
`PRAGMA user_version` counts the applied ones, and each runs in its own
transaction; applied migrations are never edited. SQLite was chosen for
one file, no server, and FTS5 full-text search for the paper library
(checked by a test).

**Ingestion.** `orbital.ingest.Downloader.fetch(source, url)` is the only
path to a public source. Each source's published rules are encoded in a
`SourcePolicy` (`orbital/ingest/sources.py`, with the rules page and the
quoted rule beside each value). Before any request the downloader checks:

1. the URL is HTTPS on one of the source's hosts;
2. a copy fetched within the freshness window is served locally (CelesTrak:
   one download per 2-hour update; arXiv: the same query at most once a day);
3. the URL is not waiting after a status the source says not to retry
   (CelesTrak: 301, 403 and 404 are "stop and report");
4. the source is not paused, either after a server error (CelesTrak: 15
   minutes after a 500 or 503) or after too many errors (ORBITAL stops at 10,
   well before CelesTrak's firewall at 50 in 2 hours);
5. the source's minimum interval has passed (arXiv: 3 s, one connection).

Redirects are reported as errors, not followed, with one exception: a single
hop over HTTPS to a host the source's policy names (NTRS answers its download
links with a 302 to a pre-signed URL on its storage bucket,
`sti-public.s3.us-gov-west-1.amazonaws.com`); the signed URL is never logged
or shown. Requests identify the software and
never the person running it, and ask for gzip. Every outcome is a row in the
`fetches` table: source, URL, time, outcome, HTTP status, size, SHA-256,
content type, license and detail. The rules are read back from that log,
so they hold across restarts. Downloads happen through the `orbital`
command, or through the API when the user submits a search or presses Add
in the Library ([ADR 0008](adr/0008-paper-library.md)), never because a page
opened.

### 4.1 The paper library (R1)

Decided in [ADR 0008](adr/0008-paper-library.md).

**Papers** are rows in `papers` (migration 2) with their authors in order,
tags, license, NTRS copyright status, text status and the download that
brought them (`fetch_id`). DOI, arXiv id, NTRS id and PDF checksum are each
unique. An import that matches one returns the existing paper before
downloading anything. Uploaded PDFs are copied to
`papers/local/<sha256>.pdf` in the data directory; arXiv and NTRS PDFs stay
where the downloader stored them, under `raw/`.

**Three routes in:**

| Route | Metadata from | Text from | License recorded |
|---|---|---|---|
| Local PDF | The PDF (best guesses, editable; order in `pdf.py`) | The PDF (pypdf) | The PDF's own, if its metadata names one |
| arXiv | The Atom API record (CC0) | The PDF, if imported with it | The PDF's license, else arXiv's default |
| NTRS | The citation record | NASA's text file, else the PDF | Copyright status, and "cite NASA STI" |

**Search** is an FTS5 table over title, authors, abstract, body and notes,
ranked by BM25 with weights 10/5/3/1/2, porter stemming and diacritics
folded. User input is quoted before it reaches FTS5. Hyphenated words
become phrases, and the last word gets a prefix match, so search works
while typing. Because the index holds stems, the last word also matches the
library's words that begin with it (from an unstemmed word list), so a word
half typed keeps its results. Results carry highlighted snippets as text
segments, never as HTML.

**Requests from other sites** are refused (HTTP 403) on every library
endpoint: the browser's `Sec-Fetch-Site` (forwarded by the `/api` proxy) or
an `Origin` that is not the API's host gives them away. A web page elsewhere
can therefore neither add, change or remove papers nor make ORBITAL download
from a source, and uploads must be sent as `application/pdf`, which no page
can send to another site without asking first.

**Verified (exit check, 2026-12-20).** 50 papers were imported for real
(20 arXiv, 20 NTRS, 10 local PDFs). Metadata matched the source records for
all 40 source imports. Random three-word title phrases and five-word
full-text phrases found the right paper in the top three for 50 of 50 and
35 of 35 papers.

### 4.2 The satellite catalog (R2)

Decided in [ADR 0009](adr/0009-satellite-catalog.md); the physics is in
[SCIENCE.md §5](SCIENCE.md).

**Snapshots.** A refresh downloads a CelesTrak group as OMM CSV through the
download layer. Content not seen before becomes a snapshot (`gp_snapshots`,
migration 4) that names the download it came from; its element sets go to
`gp_elements`, one row per catalog number, with the SGP4-derived mean
perigee and apogee heights, period and regime. The same content again
(CelesTrak's file unchanged, or the local copy within the 2-hour window)
is the same snapshot. Each group keeps its newest 12 snapshots; older ones
go, with their files, while the download log keeps its entries.

**Scheduling.** Groups the user tracks are refreshed by a thread in the API
process. Every 5 minutes it looks for tracked groups whose next download
CelesTrak's rules allow (`next_download_at`, read from the log: freshness,
stops and pauses) and downloads only those, so it never logs a refusal or a
local copy. `ORBITAL_AUTO_REFRESH=0` turns it off (the tests and the
end-to-end runs do); `orbital data refresh` does the same job from cron.

**Exploring.** `/v1/data/satellites` filters a snapshot by regime,
inclination, the mean orbit's heights (perigee at least, apogee at most),
data age and name or id, sorts on any column (unknown values last) and
pages. The CSV export applies the same filters and puts the provenance on
every row: group, snapshot, download id and time, source URL, SHA-256 and
how the derived values were computed.

**Verified (exit check, 2026-12-20).** One download of the active group
(16,954 objects) became snapshot 1; its rows, the export and the file
checksum all trace to download #1. Mean heights agree with CelesTrak's
SATCAT to a median of 2 km.

### 4.3 Real satellites (R3a)

Decided in [ADR 0010](adr/0010-sgp4-analysis.md); the physics and its
validation are in [SCIENCE.md §6](SCIENCE.md).

**From element set to answer.** The analysis endpoints take a NORAD
catalog number, look up its newest element set in the catalog (or one from
a given snapshot; migration 5 indexes element sets by catalog number),
initialize SGP4 from its OMM fields, propagate to the requested UTC times
(vectorized), and convert TEME states with Astropy: to ITRS for the ground
and for a station's view, to GCRS for an inertial state. Three days of
30-second samples (8,640 states) propagate and convert in about 50 ms; a
search for passes over 3 days takes about 0.1 s.

**What every answer carries.** The element set (name, epoch, regime) with
the snapshot and download it came from, the time's distance from the
epoch, and the model: propagator, frames, Earth orientation data (with
its version) and the accuracy to expect.

**The satellite page** (`/satellites/<id>`, linked from every row of the
catalog) shows the position now (refreshed every 10 s), the ground track
of the last orbit and the next two on a world map (with a table view), and
passes over a ground station that the user enters and that stays in their
browser.

**Checking SGP4.** `orbital analysis validate-iss` downloads NASA's ISS
ephemeris (the `nasa-iss` source) and compares it with SGP4 from the
newest ISS element set, by element-set age, in radial, in-track and
cross-track components.

### 4.4 Real satellites in 3D, statistics and orbit tools (R3b)

Decided in [ADR 0011](adr/0011-real-satellites-in-3d-and-orbit-tools.md);
the physics and its validation are in [SCIENCE.md §6.2–§10](SCIENCE.md).

**Real satellites in the 3D view.** The workbench keeps up to twelve NORAD
numbers in a store mirrored to `?sats=`. For each, a TanStack query fetches
`/v1/analysis/satellites/{norad}/ephemeris` for the clock's epoch and window
(`orbital.analysis.ephemeris`: SGP4 states and their rates, padded by half
an orbit). `physics/teme.ts` interpolates them (cubic Hermite) and turns
them into WGS-84 coordinates with the view's own GMST. The frame loop
places each marker from the ephemeris, writes the state for the panel's
readouts (`sim/live.ts`), and redraws one revolution of each orbit around
the satellite in place (`viewer/EphemerisPath.tsx`, a preallocated line
buffer). Labels that would overlap give way, the selected satellite's
first. The panel finds satellites in the largest downloaded group by name
or NORAD number.

**Population statistics.** `GET /v1/data/statistics` takes the catalog
table's filters (`orbital.catalog.statistics`, through the store's
filtered-columns query) and returns regime counts and histograms of mean
altitude and inclination, with what falls outside each; the Data page's
Population view draws them (`charts/HistogramChart.tsx`), each with its
table.

**Orbit tools on the satellite page.** `GET …/drift` (`orbital.core.j2`:
closed-form secular rates, the sun-synchronous inclination and the node's
mean local time, beside SGP4's own rates) and `GET …/transfer?to=…`
(`orbital.analysis.lambert`: aerospace-mcp's Izzo solver over a sweep of
flight times between two SGP4 states, the cheapest arc of up to three
turns, checked against the atmosphere).

**Propellant on the Transfers page.** `POST /v1/maneuvers/propellant`
(`orbital.core.propellant`, the rocket equation burn by burn) takes the
selected strategy's burns and the spacecraft in the scenario (mass, whether
it is the start or the delivered mass, Isp), which the URL carries with the
orbits.

### 4.5 Research visualizations (R4)

Decided in [ADR 0012](adr/0012-research-visualizations.md).

**Charts in the browser.** `apps/web/src/charts` holds ORBITAL's own chart
components: `HistogramChart`, `LineChart` (a numeric or UTC time axis, a
crosshair that snaps to the nearest x, arrow keys, reference lines, marked
points, stems) and `ScatterChart` (dots on a canvas under an SVG of axes and
the pointer's ring; the nearest dot within 12 px is read from a grid of
buckets, so 17,000 dots stay responsive). Each sits in a `ChartFrame` with
its table view and, where it has one, its **Figure** links (SVG, PNG). The
satellite page adds the height over time, the passes and the J2 rates
across inclinations; the Population view adds the scatter, which reads
`GET /v1/data/scatter` (every object of the filtered view, by NORAD number,
and its most crowded cells).

**Figures from the API.** `orbital.figures` draws with Matplotlib's object
API (no pyplot): `style` (the palette's light steps, checked against
`packages/golden/palette.json`), `canvas` (a page of title, subtitle,
plot or stacked panels and a source line, laid out in inches; `render`
writes SVG with a fixed hash salt and no date, or PNG at 200 dpi without
the Software tag), `marks` (bars rounded at the data end in display space,
ringed dots, dashed reference lines, the UTC axis), and one module per
subject: `population`, `satellite`, `validation`. `orbital.api.figures`
gives each charted endpoint a sibling `…/figure` with the same parameters
plus `format` (and `chart` where one endpoint feeds several charts); it
calls the data endpoint's own function and draws its result, one figure at
a time under a lock (Matplotlib shares fonts between figures). The ground
track's land is Natural Earth's 1:110m set, bundled in
`orbital/figures/data`. `orbital analysis validate-iss --figure FILE` draws
the ISS check from the command line.

| Figure endpoint | Draws | Same parameters as |
|---|---|---|
| `/v1/data/statistics/figure?chart=regimes\|inclination\|altitude&scope=` | the population charts | `/v1/data/statistics` |
| `/v1/data/scatter/figure?scope=` | inclination against mean altitude | `/v1/data/scatter` |
| `…/satellites/{norad}/track/figure?chart=map\|height&now=&station_lat=&station_lon=` | the ground track, the height over time | `…/track` |
| `…/satellites/{norad}/passes/figure` | the passes' highest elevations | `…/passes` |
| `…/satellites/{norad}/drift/figure` | J2's rates against inclination | `…/drift` |
| `…/satellites/{norad}/transfer/figure` | Δv against flight time | `…/transfer` |

### 4.6 Research reports (R5)

Decided in [ADR 0013](adr/0013-reproducible-reports.md).

`orbital.reports` has one direction: database → `inputs.freeze` → `Inputs` →
`build.build` → files. `freeze` resolves every default (time, snapshot,
departure) and copies the element sets, their download records and the cited
papers' bibliographic records. `build` restores those into an in-memory
database (`Catalog.restore`, original numbers kept), calls the functions
behind the analysis, catalog and figure endpoints, and writes `report.md`,
`data/*.csv`, `figures/*.svg`, `references.bib`, `inputs/` and
`manifest.json`. `bundle` reads and writes folders and zips (no clock in the
zip) and compares a bundle with its rebuilt self.

`POST /v1/reports` takes a satellite or population spec and answers with the
zip; nothing is stored. `ReportForm` (web, `src/reports`) sends what the page
shows: its station and pass settings and its last transfer, or the Population
view's filters and snapshot. `orbital report satellite | population |
regenerate | check` do the same work without the server. A catalog question
carries its own `now` (`_Query.now`), which a report fixes.

---

## 5. The AI assistant (M4, archived)

M4 built a Claude assistant: an MCP bridge to aerospace-mcp and an
`orbital-mcp` server, a streaming agent loop on the Messages API, a chat
panel, and a 44-question eval set graded without a model. It was removed
when ORBITAL became a research platform without an LLM layer
([ADR 0006](adr/0006-research-platform-without-llm.md)). The decisions
behind it are in [ADR 0001](adr/0001-agent-loop-in-backend.md) and
[ADR 0005](adr/0005-assistant-loop-and-bridge.md), and the code is at
commit `9f6347e`.

---

## 6. UI direction: mission control

```
┌──────────────────────────────────────────────────────────────────────────┐
│ ORBITAL ▸ Mission: LEO→GEO study    T+00:42:17 UTC   ×600 ▶  [model ⓘ]   │
├───────────────┬──────────────────────────────────────┬───────────────────┤
│ CONFIGURE     │                                      │ TELEMETRY         │
│ Orbit A  ▾    │                                      │ alt   35 786 km   │
│ a, e, i, Ω, ω │            3D VIEWPORT               │ v      3.075 km/s │
│ Orbit B  ▾    │      Earth · orbits · transfer arc   │ T      23 h 56 m  │
│ Strategy ▾    │      burn markers · ECI axes         │───────────────────│
│ [Compare]     │                                      │ Δv BUDGET         │
│               │                                      │ ▇▇▇▇▇▇ 2425.7     │
│ PRESETS       │                                      │ ▇▇▇▇   1466.8     │
│ ISS GPS GEO   │                                      │ Σ 3892.6 m/s      │
│ Molniya SSO   │                                      │                   │
├───────────────┴──────────────────────────────────────┴───────────────────┤
│ TIMELINE ──●──────────burn 1─────────────────burn 2──────────────▶       │
│ altitude(t) · speed(t) · energy(t) charts                                │
└──────────────────────────────────────────────────────────────────────────┘
```

- **Palette**: a near-black blue-grey background (`#0B0F14`-ish), layered
  panels, one accent color for interactive elements, and fixed semantic
  colors (initial orbit, target orbit, transfer arc, burns). The exact
  tokens get validated for contrast in Milestone 0.
- **Readouts**: monospaced tabular figures, units always shown, and the
  precision rules from §2.
- **The model badge (ⓘ)** sits on every result and opens its assumptions
  and warnings.
- **Research pages** (Library, Data): a readable column of cards and
  tables. Every dataset shows where it came from, when and under what
  license.
- **Accessibility**: keyboard time controls, numbers that screen readers
  can reach (the 3D view is never the only place a value appears), and
  reduced-motion support.

---

## 7. Repository layout and tooling

```
orbital/
  apps/web/               # Next.js app (pnpm)
  services/api/           # FastAPI + orbital core + storage + ingestion + `orbital` CLI (uv)
  packages/golden/        # golden test vectors (JSON), used by pytest AND vitest
  docs/                   # architecture, model card, roadmap, ADRs
  docker-compose.yml      # the full stack in containers
  .github/workflows/      # lint, typecheck, pytest, vitest, Playwright smoke
```

Pins: `aerospace-mcp` and `fastmcp` exactly in `pyproject.toml`; web
dependencies exactly in `package.json`; everything in lockfiles (`uv.lock`,
`pnpm-lock.yaml`). Upgrades of the computational stack go through the
golden-vector gate. Reasons and exceptions:
[ADR 0002](adr/0002-dependency-pins.md). The browser reaches the API through
a same-origin proxy: [ADR 0003](adr/0003-same-origin-api-proxy.md).
