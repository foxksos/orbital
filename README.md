# ORBITAL

An interactive, educational space-mission design environment. It combines
orbital mechanics, scientific computing, 3D visualization and an AI
aerospace engineering assistant.


**Status:** milestones M0–M3 are done, and M4 (the AI assistant) is built.
M4's exit check, a live run of the eval set, is still to be done.
- `/transfer`, the mission workbench: set up two circular orbits, compare
  Hohmann, plane-change and bi-elliptic strategies side by side, watch the
  chosen one fly in 3D with its burns and Δv arrows, read its Δv budget and
  telemetry, and explore the Δv against flight time and r_b trade-offs. The
  scenario lives in the URL.
- `/`, illustrative orbits (ISS-like, GEO, Molniya, a GPS-like
  constellation) around an Earth rotating at sidereal rate.
- `/model`, the model card: constants, assumptions and validity limits.
- The **Assistant** panel on every page: Claude answers questions by calling
  ORBITAL's calculation tools over MCP, shows each call and its result, and
  can open the orbits and transfers it discusses in the 3D views.

See [docs/ROADMAP.md](docs/ROADMAP.md) for what comes next.

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): analysis of the reference
  project (`cheesejaguar/aerospace-mcp`), the system architecture, MCP and
  Claude integration, and the UI direction.
- [docs/SCIENCE.md](docs/SCIENCE.md): the physical model, its assumptions
  and limits, the validity guards, and verified reference values.
- [docs/ROADMAP.md](docs/ROADMAP.md): milestones, dependencies, the
  recommended MVP and risks.
- [docs/adr/](docs/adr/README.md): architecture decision records.

## Repository layout

```
apps/web/          Next.js 16 + TypeScript: the UI and the /api proxy to FastAPI
services/api/      FastAPI (Python 3.12, uv): the API, the orbital-mcp server and the assistant
packages/golden/   golden vectors and contract fixtures shared by the Python and TypeScript tests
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

### The assistant

The **Assistant** button opens a chat with Claude, which answers through
ORBITAL's calculation tools and lists every call it makes. It needs Anthropic
credentials on the API service only; without them the rest of ORBITAL works
and the panel says what is missing. Sign in with the `ant` CLI (a Claude
Console account) and tell the API to use that sign-in:

```bash
ant auth login
```

```bash
ORBITAL_ASSISTANT_ENABLED=1 pnpm dev:api
```

Or set `ANTHROPIC_API_KEY` in the API's environment instead (the
containerized stack passes it through from your shell). Restart the API after
either. Spending is capped per conversation and per day (estimated, $1 and
$10 by default); every limit can be changed with an `ORBITAL_ASSISTANT_*`
variable (`services/api/src/orbital/assistant/settings.py`). Conversations
are kept in memory only and are gone when the API restarts.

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

Three files are generated and committed. CI fails if any is stale.

- **API types**: after changing an endpoint, run `pnpm gen:openapi`. It
  rewrites `services/api/openapi.json` and
  `apps/web/src/lib/api/schema.d.ts`.
- **Golden vectors**: `packages/golden/transfers.json` comes from
  `packages/golden/derive.py`. Run `pnpm gen:golden` and review the diff.
- **Assistant event stream**: `packages/golden/assistant-stream.sse` is one
  recorded answer stream, read by both test suites. After changing the
  assistant's events, run `ORBITAL_UPDATE_FIXTURES=1 uv run pytest
  tests/test_assistant_contract.py` in `services/api` and update
  `apps/web/src/assistant/events.ts`.

### The assistant eval

`services/api/evals/` holds the M4 eval set: 44 questions, graded without
a model. Every number in an answer must trace to a tool result, the right
tools must be called, and assumptions and limitations must be stated. The
graders run in `pnpm check:api`. A live run calls Claude, costs money
(an estimated $2–6 for the whole set) and needs credentials:

```bash
cd services/api && uv run python evals/run_eval.py --max-cost 5
```

Before the first question, the runner checks the credentials and access to
the model with one free Models API call, and stops with exit code 2 if either
is missing. `--max-cost` is a hard ceiling on estimated spend at list prices, not the
actual bill. Each model request reserves its worst-case estimate (about
$0.90, mostly the 16,000-token output limit) before it is sent, so a run stops
once the spend plus that reservation would pass the cap, roughly $4 into a $5
run. Questions the budget stops are listed as skipped and left out of the
grades; re-run them with `--ids`. `--concurrency 1` lets the most questions
fit. `--case-timeout` limits each question (by default, the assistant's
configured turn timeout).

## Dependency upgrades

`aerospace-mcp` and `fastmcp` are pinned exactly. An upgrade must keep
`services/api/tests/test_dependency_gate.py` green; reasons and exceptions are
in [ADR 0002](docs/adr/0002-dependency-pins.md).
