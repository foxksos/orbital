# 0003: The browser reaches the API through a same-origin Next.js proxy

- Status: accepted (2026-12-17)

## Context

The browser needs the FastAPI service for calculations now and for the
assistant's server-sent events in M4. Options: call FastAPI directly
(CORS, and an API address baked into the client bundle at build time), or
proxy through the Next.js server.

## Decision

A route handler at `apps/web/src/app/api/[...path]/route.ts` forwards
`/api/health` and `/api/v1/**` to `ORBITAL_API_URL`, read at request time.

- Only the `health` and `v1` roots are forwarded; empty, `.` and `..`
  segments are rejected; decoded segments are re-encoded so they cannot add
  path levels.
- Only allowlisted headers pass in either direction (no cookies upstream).
- Bodies stream through unchanged, so SSE works without buffering.
- An unreachable API becomes a 502 with a JSON `detail`.

## Consequences

- One origin, so no CORS configuration, and the API address is a runtime
  setting (the same image runs locally and in Compose).
- One extra hop for each request, negligible next to calculation and model
  latency.
