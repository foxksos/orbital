# ORBITAL: Architecture Proposal

Status: **proposal, not built yet.** Companion documents:
[ROADMAP.md](ROADMAP.md) (milestones, dependencies, MVP) and
[SCIENCE.md](SCIENCE.md) (physical model, assumptions, validation).

ORBITAL is an educational environment for designing space missions. It
combines a 3D view of Earth and its orbits, orbital-transfer calculations,
comparisons between maneuver strategies, and a Claude assistant. The
assistant computes through the same validated tools the UI uses, and it
reaches them over MCP.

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
expose its full tool surface.

---

## 2. Design principles

1. **One source of numerical truth.** Every number shown as a result comes
   from the Python backend, whether the UI or the assistant asked for it.
   The browser does math only to animate (Kepler propagation), and that
   code is held to the same golden test values.
2. **Every result carries its assumptions.** API responses include a
   `model` block (dynamics, frame, constants, validity warnings). The UI
   shows it as a badge on each result card (SCIENCE.md §2).
3. **The assistant never does arithmetic in prose.** Each number in its
   answers must trace to a tool call, and the UI shows those calls as a
   calculation trace.
4. **Honest precision.** Show Δv to 0.1 m/s and times to the second, with
   units, never `2425.729908946305`.
5. **Small, typed contracts.** The backend's OpenAPI schema generates the
   TypeScript types, and MCP tool schemas come from the same Pydantic
   models.

---

## 3. System architecture

```mermaid
graph LR
  subgraph Browser["Browser: Next.js + TypeScript"]
    UI[Mission-control UI<br/>panels, forms, readouts]
    V3D[3D viewport<br/>React Three Fiber]
    CH[Charts<br/>time series, Δv budgets]
    KEP[Kepler animator<br/>TS, visual only]
    CHAT[Assistant panel<br/>streamed text + tool trace]
  end

  subgraph API["Backend: FastAPI (Python 3.12)"]
    REST[REST API<br/>/orbits /maneuvers /compare]
    CORE[orbital_core<br/>validation, assumptions,<br/>bi-elliptic, plane change, compare]
    ASSIST[assistant<br/>Claude loop + SSE]
    BRIDGE[MCP bridge<br/>allowlist, error normalization]
    OMCP[orbital-mcp server<br/>FastMCP: ORBITAL tools]
    AMCP[aerospace-mcp server<br/>pinned, in-process]
    LIB[(aerospace_mcp.integrations<br/>Rust core)]
  end

  CLAUDE[(Claude API)]

  UI -->|typed fetch| REST
  CHAT -->|POST + SSE| ASSIST
  REST --> CORE --> LIB
  ASSIST <-->|messages, tool_use| CLAUDE
  ASSIST --> BRIDGE
  BRIDGE -->|MCP, in-memory transport| OMCP
  BRIDGE -->|MCP, in-memory transport| AMCP
  OMCP --> CORE
  AMCP --> LIB
  ASSIST -.->|scene directives| V3D
  KEP --> V3D
  REST --> CH
```

### 3.1 Frontend (`apps/web`)

| Concern | Choice | Why |
|---|---|---|
| Framework | Next.js (App Router) + TypeScript (strict) | As proposed. The workbench is client-heavy, so the 3D route is a client component. |
| 3D | three.js via **React Three Fiber**, with three.js's own add-ons for camera controls and wide lines | Declarative scene graph that matches React state. drei was left out: its dependency tree is large and the viewer needs only two add-ons ([ADR 0004](adr/0004-3d-stack.md)). |
| State | Zustand (scene and time state), TanStack Query (server data) | The time slider updates 60×/s without re-rendering the whole tree. |
| Charts | Hand-built SVG components (`src/charts/`): the trade-off charts are static, so no chart library is needed. uPlot stays an option if real-time series arrive (M5) | Thin marks, dashed reference lines labeled with name and value, text in text colors only, a palette checked for color-vision deficiency, a table view per chart and keyboard-reachable tooltips. |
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
    api/         # FastAPI routers (thin)
    mcp_server/  # orbital-mcp: FastMCP tools built on core
    assistant/   # Claude loop, MCP bridge, SSE, prompts
  tests/
```

Planned endpoints for the MVP (all SI internally; the UI converts for
display):

| Method | Path | Purpose |
|---|---|---|
| POST | `/v1/orbits/properties` | Elements → period, apsides, energy, velocities |
| POST | `/v1/orbits/sample` | Elements → sampled ECI positions for drawing (two-body) |
| POST | `/v1/maneuvers/hohmann` | Circular → circular coplanar transfer |
| POST | `/v1/maneuvers/bi-elliptic` | Three-burn transfer for a given r_b |
| POST | `/v1/maneuvers/bi-elliptic/sweep` | Δv and flight time across r_b, from the larger radius to Earth's SOI (data for the trade chart) |
| POST | `/v1/maneuvers/plane-change` | Pure or combined with a transfer burn |
| POST | `/v1/maneuvers/compare` | Several strategies → table + trajectories + Δv/TOF trade data |
| GET | `/v1/model-card` | Constants, assumptions and validity limits (feeds the UI and the assistant) |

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

## 4. MCP integration

ORBITAL runs **two MCP servers inside the backend process**. The assistant
reaches them through an MCP client over FastMCP's in-memory transport. I
verified that this works with the installed package (§1.3).

| Server | Tools exposed to Claude (allowlist, M4) |
|---|---|
| `aerospace-mcp` (pinned) | `convert_units`, and `state_vector_to_elements` behind a strict argument model (upstream's schema is an untyped object). M5 adds `propagate_orbit_j2`, `calculate_ground_track`, `orbital_rendezvous_planning` and `lambert_problem_solver`, each once it has its assumptions and golden tests. Upstream's `hohmann_transfer` stays hidden: orbital-mcp's version adds validity notices and reports Δv magnitudes. |
| `orbital-mcp` (ours) | `hohmann_transfer`, `plane_change_transfer`, `bi_elliptic_transfer`, `compare_transfers`, `bi_elliptic_sweep`, `orbit_properties`, `get_model_card`, and the **scene tools** `show_orbit` and `show_transfer`. Scene tools compute nothing new: they check a scenario and return a directive that the browser opens in its 3D views. |

orbital-mcp's tools are built for a language model
([ADR 0005](adr/0005-assistant-loop-and-bridge.md)). They take altitudes in
km, so the model never converts altitude to radius in its head. They return
values rounded to the precision the UI shows, with assumptions and notices
attached. `compare_transfers` also reports how much more Δv and time each
strategy needs than the best one, so an answer needs no arithmetic.

What the **MCP bridge** (`orbital/assistant/bridge.py`) does:
- It lists tools from both servers and keeps only each server's allowlist;
  a missing tool fails at startup. It builds the Claude tool definitions
  once, sorted by name, so the head of every request's cached prefix is
  byte-identical. Every tool streams its input (`eager_input_streaming`).
- It requires every result to be JSON. Plain text (aerospace-mcp's
  `"Error: unknown unit"`), an `"error"` key or an MCP error becomes a
  `tool_result` with `is_error: true`, which fixes gap 2.
- It enforces a timeout per call and a cap on result size. Arguments are
  validated by the servers (Pydantic) or by an adapter model.
- It returns each call's arguments, result and duration, which the loop
  streams as `tool_call` / `tool_result` events, so the UI can show the work.

**Why a local bridge and not Claude's hosted MCP connector?** The hosted
connector (`mcp_servers` + `mcp_toolset`) needs the MCP server reachable at
a public HTTPS URL, which rules out local development and exposes the
calculation server. The bridge keeps both servers private, works offline
in development, and gives us the allowlist and error fixes. If a public
MCP endpoint is wanted later (say, for using ORBITAL tools from Claude
Desktop), FastMCP can serve `orbital-mcp` over Streamable HTTP without any
code changes.

---

## 5. Claude integration

**Model:** `claude-opus-5-5`, with adaptive thinking (it cannot be
disabled on this model) and streaming. Effort is set explicitly to
`medium`, the model's default. The eval decides whether multi-step
"design a mission" requests justify `high`; on this model, changing effort
mid-conversation would also invalidate the cached history.

**Where the agent loop runs: decided, option (B)**
([ADR 0001](adr/0001-agent-loop-in-backend.md)). The two options were:

| | (A) Managed Agents | (B) Messages API, loop hosted in FastAPI |
|---|---|---|
| Who runs the loop | Anthropic runs the loop and a per-session container | Our backend (≈150 lines, or the SDK's tool runner) |
| Our calculation tools | Custom tools: Anthropic sends an event, our backend runs the tool and posts the result | Normal client tools in the same process |
| Status and cost | Beta. Bills session runtime on top of tokens. Keeps session history until deleted. | GA. Tokens only. We decide what is stored. |
| What it adds | Hosted sandbox (bash/code), versioned agent configs, long sessions | Full control of streaming, trace events and the allowlist |

Anthropic's general guidance makes Managed Agents the default for agents.
**ORBITAL uses (B).** Every tool is a deterministic local
function, so the hosted sandbox would go unused. History retention
matters for an education app that students may use. The custom-tool
event round-trip with reconnection is not simpler than a Messages loop.
The assistant sits behind a small `AgentRuntime` interface, so switching
to (A) later is contained.

**Loop design (B):**
- `POST /v1/assistant/messages` streams Server-Sent Events: `session`,
  `text`, `tool_call`, `tool_result`, `scene`, `done` and `error`, with
  keep-alive comments while Claude thinks. Admission checks (session, rate,
  budgets) happen before the stream opens, so refusals are plain HTTP
  errors. `GET /v1/assistant/status` says whether the server has
  credentials. `packages/golden/assistant-stream.sse` pins the event shapes
  for both test suites.
- **The loop** ([ADR 0005](adr/0005-assistant-loop-and-bridge.md)) is
  hand-written. It re-parses each streamed tool input strictly before running
  it (the API does not validate streamed inputs). It runs every tool call of a
  round and answers them in one user turn. It keeps the history append-only and
  drops a failed turn as a whole, whether it failed by refusal, API error,
  round cap, timeout or a client that disconnected.
- The system prompt is frozen and versioned. It contains the role, the
  rule that "every number must come from a tool result; if no tool
  covers it, say so", the model card text, and the expected style
  (explain the physics, state assumptions, give units).
- **Prompt caching**: render order is tools → system → messages. The tool
  list is deterministic and the system prompt is frozen, so the prefix
  stays cached; automatic caching places the breakpoint on the growing
  history. What the user is looking at goes into a mid-conversation
  `role: "system"` message after their turn, only when it changes. The
  server writes it from numbers and fixed choices the browser sends, so no
  browser text reaches the system role. Each request logs
  `cache_read_input_tokens`, and a test checks that every request repeats
  the previous one as its prefix.
- **Tool choice**: `auto`, steered by the prompt. Forced `tool_choice`
  returns an error on this model.
- **Refusals**: check `stop_reason` before reading content, and enable
  server-side fallbacks (`fallbacks: "default"` with the
  `server-side-fallback-2026-07-01` beta). After a fallback mid-answer, the
  declined attempt's thinking and tool calls are neither run nor echoed.
  Thinking keeps its default (omitted) display, because a fallback model may
  not accept progress updates; the panel shows the tool cards and a
  "Thinking…" line instead.
- **Guardrails** (`orbital/assistant/settings.py`, each overridable with an
  `ORBITAL_ASSISTANT_*` variable): 8 model requests per message, a 240 s
  turn timeout, 4,000-character messages, 6 messages a minute and 40 per
  conversation. Before each model request, its worst-case estimated list-price
  spend is reserved against the $10-per-day process budget, and the actual
  estimate replaces the reservation when the response completes, so the
  day's estimated spend never passes its budget. The $1 per-conversation
  budget is checked when each message arrives: worst-case reservations of
  about $0.90 against it would refuse a conversation's second question. The
  eval's `--max-cost` is the daily budget of its run, so it is the same hard
  ceiling; a run can stop early and lists the questions it skipped. At most 4
  turns run at once. The API key stays
  on the server, and no tool touches the filesystem or the network.
  Conversations live in memory only. Until authentication arrives (M6), the
  process-wide limits are the ones that bound spending.
- **Evals** (Milestone 4 exit criterion): `services/api/evals`, 44
  mission questions with deterministic graders. They check (1) that each
  number in an answer matches a tool output, the question, the view or a
  short list of reference values, after rounding or a unit-prefix change;
  (2) that the right tools were chosen; (3) that the answer states its
  assumptions, or its limits for out-of-scope questions; and (4) that scene
  requests offer a scene.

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
│ altitude(t) · speed(t) · energy(t) charts                   │ ASSISTANT ▸ │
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
- **Assistant panel**: dockable. Tool calls render as compact cards
  ("hohmann_transfer · r₁ 6678 km → r₂ 42 164 km · 3892.6 m/s"), and
  scene directives can be applied to the 3D view with one click.
- **Accessibility**: keyboard time controls, numbers that screen readers
  can reach (the 3D view is never the only place a value appears), and
  reduced-motion support.

---

## 7. Repository layout and tooling

```
orbital/
  apps/web/               # Next.js app (pnpm)
  services/api/           # FastAPI + orbital core + MCP + assistant (uv)
  packages/golden/        # golden test vectors (JSON), used by pytest AND vitest
  docs/                   # this proposal, the model card, ADRs
  docker-compose.yml      # the full stack in containers
  .github/workflows/      # lint, typecheck, pytest, vitest, Playwright smoke
```

Pins: `aerospace-mcp` and `fastmcp` exactly in `pyproject.toml`; web
dependencies exactly in `package.json`; everything in lockfiles (`uv.lock`,
`pnpm-lock.yaml`). Upgrades of the computational stack go through the
golden-vector gate. Reasons and exceptions:
[ADR 0002](adr/0002-dependency-pins.md). The browser reaches the API through
a same-origin proxy: [ADR 0003](adr/0003-same-origin-api-proxy.md).
