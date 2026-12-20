# ORBITAL

An aerospace research and analysis platform. It brings together a library
of scientific papers, public aerospace data downloaded within each source's
rules, validated orbital-mechanics calculations, 3D visualization, and
generated reports. It runs locally, on public data and local computation,
with no paid AI service.


**Status:** the orbital-mechanics workbench (M0–M3) and the research
foundations (R0) are done; the paper library (R1) is next.
- `/transfer`, the mission workbench: set up two circular orbits, compare
  Hohmann, plane-change and bi-elliptic strategies side by side, watch the
  chosen one fly in 3D with its burns and Δv arrows, read its Δv budget and
  telemetry, and explore the Δv against flight time and r_b trade-offs. The
  scenario lives in the URL.
- `/`, illustrative orbits (ISS-like, GEO, Molniya, a GPS-like
  constellation) around an Earth rotating at sidereal rate.
- `/model`, the model card: constants, assumptions and validity limits.
- `/data`, the public sources ORBITAL downloads from (arXiv, CelesTrak,
  NASA NTRS), each source's rules, and the log of every download with its
  time, license and checksum.
- `/library`, the paper library: empty until R1 brings imports and search.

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
named volume. Downloads from public sources happen only through the
`orbital` command, within each source's published rules (see `/data`):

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

### The containerized stack

```bash
docker compose up --build
```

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

Two files are generated and committed. CI fails if either is stale.

- **API types**: after changing an endpoint, run `pnpm gen:openapi`. It
  rewrites `services/api/openapi.json` and
  `apps/web/src/lib/api/schema.d.ts`.
- **Golden vectors**: `packages/golden/transfers.json` comes from
  `packages/golden/derive.py`. Run `pnpm gen:golden` and review the diff.

## Dependency upgrades

`aerospace-mcp` and `fastmcp` are pinned exactly. An upgrade must keep
`services/api/tests/test_dependency_gate.py` green; reasons and exceptions are
in [ADR 0002](docs/adr/0002-dependency-pins.md).
