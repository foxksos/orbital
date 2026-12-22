# ORBITAL

An aerospace research and analysis platform. It brings together a library
of scientific papers, public aerospace data downloaded within each source's
rules, validated orbital-mechanics calculations, 3D visualization, and
generated reports. It runs locally, on public data and local computation,
with no paid AI service.


**Status:** the orbital-mechanics workbench (M0–M3), the research
foundations (R0), the paper library (R1), the data explorer (R2),
orbital analysis (R3a and R3b: SGP4, real satellites in 3D, population
statistics, J2 drift, Lambert transfers and the rocket equation),
research visualizations (R4: a chart and table for every analysis, each
downloadable as a report figure) and reports that can be made again (R5)
are done.
- `/transfer`, the mission workbench: set up two circular orbits, compare
  Hohmann, plane-change and bi-elliptic strategies side by side, watch the
  chosen one fly in 3D with its burns and Δv arrows, read its Δv budget,
  the propellant it takes (the rocket equation, for your spacecraft's mass
  and engine) and telemetry, and explore the Δv against flight time and r_b
  trade-offs. The scenario lives in the URL.
- `/`, the 3D view: real catalog satellites where SGP4 puts them (find them
  by name or NORAD number; each is labeled with its model and data age, and
  `?sats=25544,20580` opens a set), beside illustrative orbits (ISS-like,
  GEO, Molniya, a GPS-like constellation), around an Earth rotating at
  sidereal rate.
- `/model`, the model card: constants, assumptions and validity limits.
- `/data`, the satellite catalog: download any of CelesTrak's groups (the
  active-satellite catalog, stations, GPS, Starlink, …), browse its objects
  by regime, inclination, mean perigee and apogee and data age, see the
  population of the same selection (regimes, mean altitude, inclination,
  and every object on the inclination–altitude plane with where they
  crowd), export CSV that names the download every row came from, and have chosen
  groups refreshed on schedule. Below it, the public sources ORBITAL downloads
  from (arXiv, CelesTrak, NASA NTRS, NASA's ISS trajectory), their rules,
  and the log of every download with its time, license and checksum.
- `/satellites/<NORAD id>`, one satellite propagated with SGP4 (open it
  from the catalog): where it is now, its ground track on a world map and
  its height over time, its passes over a ground station you enter, how J2
  turns its orbit (and whether it is sun-synchronous, with its node's local
  time, and the rates across inclinations), and the Δv to reach another
  catalog satellite (Lambert, over a range of flight times), each result
  naming the element set and download it came from.

Every chart on the Data and satellite pages has a table view and a
**Figure** link: the API draws the same result with Matplotlib as SVG (for
reports) or PNG, in the app's palette stepped for white paper, with a
source line naming the data and its download
([ADR 0012](docs/adr/0012-research-visualizations.md)). The same inputs give
the same file.
- `/library`, the paper library: add PDFs from your computer, or search
  arXiv and NASA's Technical Reports Server and add papers from them. Search
  the full text with filters for year, source, tag and author, tag papers,
  keep notes, correct metadata, and export BibTeX.

The M4 AI assistant was archived when the direction changed
([ADR 0006](docs/adr/0006-research-platform-without-llm.md)). See
[docs/ROADMAP.md](docs/ROADMAP.md) for milestones R1–R5.

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): analysis of the reference
  project (`cheesejaguar/aerospace-mcp`), the system architecture, storage
  and ingestion, and the UI direction.
- [docs/SCIENCE.md](docs/SCIENCE.md): the physical model, its assumptions
  and limits, the validity guards, and verified reference values.
- [docs/ROADMAP.md](docs/ROADMAP.md): milestones, dependencies, the
  recommended MVP and risks.
- [docs/adr/](docs/adr/README.md): architecture decision records.

## Repository layout

```
apps/web/          Next.js 16 + TypeScript: the UI and the /api proxy to FastAPI
services/api/      FastAPI (Python 3.12, uv): the API, local storage, ingestion, the `orbital` command
packages/golden/   golden test vectors shared by the Python and TypeScript tests
docs/              architecture, model card, roadmap, decision records
```

## Prerequisites

- [uv](https://docs.astral.sh/uv/) 0.11 (it installs Python 3.12 for you)
- Node.js 22 or later, with pnpm 10 (`corepack enable` provides the pinned
  version)
- Docker, only for the containerized stack

## Run it locally

Install dependencies once:

```bash
pnpm install
```

```bash
cd services/api && uv sync
```

Then start the API and the web app in two terminals:

```bash
pnpm dev:api
```

```bash
pnpm dev:web
```

Open http://127.0.0.1:3000/transfer for the mission workbench, or
http://127.0.0.1:3000 for the orbits view (add `?epoch=2026-12-18T12:00:00Z`
to either to start from a fixed instant). http://127.0.0.1:3000/status shows the API
version and whether aerospace-mcp's native orbital core works. The API's own
docs are at http://127.0.0.1:8000/docs.

The web app reaches the API through its `/api` route
([ADR 0003](docs/adr/0003-same-origin-api-proxy.md)). Set `ORBITAL_API_URL`
if the API runs somewhere other than `http://127.0.0.1:8000`.

### Local data and downloads

ORBITAL keeps its database and downloaded files in one data directory:
`services/api/data` when the API runs with `pnpm dev:api` (gitignored), or
wherever `ORBITAL_DATA_DIR` points. The containerized stack keeps it in a
named volume. Downloads from public sources happen through the `orbital`
command, when you search or add papers in the Library or download a
satellite group on the Data page, and on schedule for the groups you track,
always within each source's published rules (see `/data`):

```bash
cd services/api && uv run orbital ingest sources
```

```bash
uv run orbital ingest fetch celestrak "https://celestrak.org/NORAD/elements/gp.php?GROUP=STATIONS&FORMAT=csv"
```

```bash
uv run orbital ingest log
```

A second fetch of the same URL within CelesTrak's 2-hour update cycle is
served from the local copy, without a request. `uv run orbital db status`
shows where the data lives.

### The satellite catalog from the command line

The Data page's catalog is also a command (run from `services/api`).
Download a group, then list it or export it:

```bash
uv run orbital data refresh active
```

```bash
uv run orbital data list active --regime GEO --sort apogee
```

```bash
uv run orbital data export active --out active.csv
```

`orbital data groups` lists CelesTrak's groups. `orbital data track GROUP`
has the API refresh a group as CelesTrak updates it (every 2 hours, at most
one download per update) while it runs; set `ORBITAL_AUTO_REFRESH=0` to
turn that off, and refresh from cron instead:

```text
17 */2 * * *  cd /path/to/orbital/services/api && uv run orbital data refresh
```

### Satellite analysis from the command line

With a group downloaded (above), SGP4 answers for any satellite in it:

```bash
uv run orbital analysis where 25544
```

```bash
uv run orbital analysis passes 25544 --lat 51.4779 --lon -0.0015 --days 2
```

`orbital analysis validate-iss` downloads NASA's published ISS trajectory
and shows how far SGP4 is from it, by the element set's age (SCIENCE.md
§6.1). Add `--figure iss-check.svg` (or `.png`) to draw it too.

### Reports from the command line

The satellite page and the Data page's Population view end in **Create a
report**. The same from the command line, to a new folder or a `.zip`:

```bash
uv run orbital report satellite 25544 --lat 51.4779 --lon -0.0015 --to 48274 --out iss.zip
```

```bash
uv run orbital report population --group active --regime LEO --cite 3,7 --out leo.zip
```

A report is Markdown, CSV and figures, with its sources, assumptions and the
papers you cite. It also carries everything it was made from, so it can be
made again after the catalog has moved on, on any machine
([ADR 0013](docs/adr/0013-reproducible-reports.md)). This does that and
compares every file:

```bash
uv run orbital report check iss.zip
```

### The paper library from the command line

Everything the Library page does is also a command (run from
`services/api`). Add PDFs, or whole folders of them:

```bash
uv run orbital library import ~/papers
```

Search arXiv or NTRS, then add papers by id (`--no-pdf` for metadata and
abstract only):

```bash
uv run orbital library arxiv "hohmann transfer"
```

```bash
uv run orbital library add-arxiv 2508.03466
```

```bash
uv run orbital library ntrs "rendezvous orbit"
```

```bash
uv run orbital library add-ntrs 19650002270
```

Search the library, and export BibTeX (all papers, or one tag):

```bash
uv run orbital library search '"orbit raising" low thrust'
```

```bash
uv run orbital library export --tag thesis --out thesis.bib
```

Papers added from arXiv or NTRS carry the source's metadata. For a PDF from
your computer, ORBITAL guesses title, authors and year from the file; check
them in the paper's details, where they can be edited. arXiv PDFs are for
personal research use, so ORBITAL keeps them in the data directory and
serves them only to you. Set `ORBITAL_SERVE_PDFS=0` if the API is ever
reachable by others. Each NTRS record's copyright status is stored and
shown with the paper.

### The containerized stack

```bash
docker compose up --build
```

Then open http://localhost:3000. The stack listens on this machine only, and
the API has no port of its own: the web app reaches it inside the stack.

### On your own server

HTTPS and a login in front, for you alone, from any browser:
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md). It also covers backups
(`orbital db backup`), which work for a local ORBITAL too.

## Checks

These are the same checks CI runs:

```bash
pnpm check:api
```

```bash
pnpm check:web
```

```bash
pnpm test:e2e
```

The end-to-end test starts both servers itself. On a new machine, install
its browser first with `pnpm --filter web exec playwright install chromium`.

### Generated files

These files are generated and committed. CI fails if one is stale.

- **API types**: after changing an endpoint, run `pnpm gen:openapi`. It
  rewrites `services/api/openapi.json` and
  `apps/web/src/lib/api/schema.d.ts`.
- **Golden vectors**: `packages/golden/transfers.json` and
  `propagation.json` come from `packages/golden/derive.py`. Run
  `pnpm gen:golden` and review the diff.
- **The 3D view's parity file**: `packages/golden/satellite_parity.json`
  comes from the backend. After changing the ephemeris sampling, run
  `uv run python scripts/derive_satellite_parity.py` in `services/api`.
- **The palette**: `packages/golden/palette.json` is written by hand. It
  holds both steps of each series color: the web tokens and the figure style
  are tested against it, so change all three together.

## Dependency upgrades

`aerospace-mcp` and `fastmcp` are pinned exactly. An upgrade must keep
`services/api/tests/test_dependency_gate.py` green; reasons and exceptions are
in [ADR 0002](docs/adr/0002-dependency-pins.md).
