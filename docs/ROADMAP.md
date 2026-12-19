# ORBITAL: Milestones, Dependencies and MVP

See [ARCHITECTURE.md](ARCHITECTURE.md) for the system design and
[SCIENCE.md](SCIENCE.md) for the physical model.

Sizes are relative (S < M < L), not calendar estimates.

---

## Recommended MVP

> **An Earth-orbit transfer workbench, with an AI tutor that computes
> through the same validated tools.**

| In the MVP | Not in the MVP (later milestones) |
|---|---|
| Circular and elliptical Earth orbits from classical elements, plus presets (ISS, GPS, GEO, Molniya, sun-synchronous) | J2 propagation and ground tracks (M5) |
| Interactive 3D Earth (rotation by GMST), orbit drawing, satellite animation with time controls | Lambert solver, porkchop plots, interplanetary view (M5) |
| Hohmann, bi-elliptic and plane change (separate or combined), with Δv per burn, total Δv, transfer time and a burn timeline | Rendezvous and phasing (M5) |
| Side-by-side comparison of strategies, with a Δv-vs-TOF trade chart | Propellant mass and the rocket equation (M5) |
| Assumptions and warnings on every result (the model card) | TLE import with SGP4, live satellite catalog (M5+) |
| Claude assistant: allowlisted MCP tools, streamed answers, visible tool trace, "show in 3D" | User accounts, saved missions in a database (M6). The MVP shares scenarios through URL state only. |
| Runs locally with `docker compose up` | Public deployment, auth, billing protection (M6) |

Why this cut:
- It covers every core feature on your list, with sound physics that is
  closed-form and verified, the cheapest kind to test thoroughly.
- Everything in the MVP stays inside the two-body model, so the
  limitations are easy to state honestly.
- It goes end to end through every layer (UI → API → core → MCP →
  Claude), so the risky integrations get proven early.
- The aerospace-mcp features with the largest assumption sets (J2 ground
  tracks, interplanetary) wait until the validation harness exists.

There is an internal checkpoint, **MVP-α (M0–M3)**: the workbench without
AI. It is demoable on its own and de-risks the physics and 3D before any
spending on Claude tokens.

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

### M4: AI assistant (M–L)
*Depends on M1 (tools) and M3 (scene directives to render).*
- `orbital-mcp` server: our tools plus scene tools (`show_orbit`,
  `show_transfer`).
- The MCP bridge: in-process client to both servers, allowlist, error
  normalization, trace events.
- The Claude loop (Messages API, `claude-opus-5-5`, streaming, adaptive
  thinking, prompt caching, server-side refusal fallbacks), SSE to the
  browser.
- The assistant panel: streamed markdown, tool-trace cards, "apply to
  viewer".
- Guardrails: an iteration cap, per-session token and rate budgets, the
  key on the server only.
- An eval set of 30–50 questions, checking that each number in an answer
  traces to a tool output, that the right tools were chosen, and that
  assumptions are stated.

**Exit (MVP):** the eval passes its agreed thresholds (for example, 100%
of numbers trace to tool outputs and ≥ 90% of tool choices are correct);
typical questions get their first token in under 3 s.

**Status:** built; the exit check (a live eval run) is pending, because it
needs Anthropic credentials and spends money.
- `orbital-mcp` (`services/api/src/orbital/mcp_server`): nine tools, seven
  that calculate and two scene tools. They take altitudes in km and return
  values rounded for display, with assumptions attached
  ([ADR 0005](adr/0005-assistant-loop-and-bridge.md)).
- The bridge exposes those tools plus aerospace-mcp's `convert_units` and
  `state_vector_to_elements` (the latter behind a strict argument model).
- The loop, the guardrails and `POST /v1/assistant/messages` (SSE). They are
  tested offline against the real SDK with a scripted Claude: refusals,
  fallbacks mid-answer, truncated or malformed tool input, API errors, the
  round cap, rollback of failed turns, budgets and rate limits.
- The panel on every page: streamed Markdown, a card per tool call, and
  "Open in 3D view" for the transfer workbench and the orbit viewer. Covered
  end to end in `apps/web/e2e/assistant.spec.ts`.
- The eval (`services/api/evals`): 44 questions in 9 categories with
  deterministic graders (number tracing, tool choice, assumptions,
  limitations, scenes). Thresholds: 100% numbers traced; ≥ 90% tool choice,
  assumptions, limitations and scenes; ≥ 95% of turns completed. Latency is
  reported as the time to the first event and to the first text.

### M5: Advanced mechanics (L, can be split up)
*Depends on M4 for assistant access; the UI parts depend only on M3.*
- J2 propagation, RAAN/ω drift visualization, ground tracks on the globe.
- Rendezvous and phasing.
- Lambert solver, a porkchop plot, a heliocentric view (patched conic).
- Rocket equation and propellant budgets (user-supplied Isp).
- Optional: TLE import with SGP4. That needs a dedicated SGP4 library,
  because TLEs are not compatible with RK4/J2 propagation.

### M6: Hardening and deployment (M)
- Auth (needed before any public AI endpoint), abuse and cost controls,
  observability (request tracing, token-usage dashboards).
- An accessibility audit; performance budgets.
- A deployment target (for example, web on Vercel and the API in a
  container on Fly or Render, or one container for both).
- Persistence for saved missions, if wanted.

---

## Dependency graph

```mermaid
graph LR
  M0[M0 Foundations] --> M1[M1 Physics core + API]
  M0 --> M2[M2 3D visualization]
  M1 -. golden vectors .-> M2
  M1 --> M3[M3 Workbench]
  M2 --> M3
  M3 --> A((MVP-α))
  M1 --> M4[M4 AI assistant]
  M3 --> M4
  M4 --> B((MVP))
  M3 --> M5[M5 Advanced mechanics]
  M4 --> M5
  B --> M6[M6 Hardening + deploy]
```

External dependencies:

| Dependency | Needed by | Note |
|---|---|---|
| `aerospace-mcp` 0.2.0 (PyPI wheels) | M1 | Alpha; pinned and wrapped behind an adapter |
| `fastmcp` | M1 (pin), M4 (bridge) | Breaking renames between majors; pinned |
| NASA Blue Marble textures | M2 | Public domain; bundle downsized versions |
| Anthropic credentials | M4 | API service only (`ANTHROPIC_API_KEY` or an `ant auth login` profile); the MVP runs locally |

---

## Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| The browser animator and the backend physics drift apart | Animation disagrees with the numbers | Shared golden vectors; parity test in CI |
| aerospace-mcp churn (alpha, single maintainer) | Upgrades break things | Exact pins, an adapter layer, our own known-answer tests, upgrade gate |
| The assistant states numbers it did not compute | Teaches wrong physics | Tool-only rule for numbers, visible trace, eval gate |
| Users read idealized results as real mission data | Misplaced trust | Model badge on every result, validity guards, disclaimer |
| AI cost or abuse once public | Spending | Budgets and rate limits in M4; auth before any public deploy (M6) |
| 3D precision and performance at GEO-to-lunar scales | Jitter, slow frames | Scene units, log depth, floating origin, instancing |
| Scope creep (49 tools are tempting) | MVP slips | Allowlist; any new feature lands only with its assumptions and golden tests |

---

## Decisions

1. **Where the Claude agent loop runs: decided.** In our FastAPI backend,
   on the Messages API ([ADR 0001](adr/0001-agent-loop-in-backend.md)).
2. **Deployment target and public access.** Not needed until M6; the MVP
   runs locally.
3. **MVP scope.** Is the MVP above the right cut, or should something
   from M5 (for example, J2 ground tracks) move into it?
