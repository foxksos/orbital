# 0002: Exact pins for the computational stack

- Status: accepted (2026-12-17)

## Context

ORBITAL's numbers come from `aerospace-mcp` (alpha, v0.2.0, released
2026-12-11), served over MCP by `fastmcp`. Upstream declares
`fastmcp>=2.11.3` and locks 2.11.3, but a fresh install resolves the newest
release.

## Decision

1. `aerospace-mcp==0.2.0` and `fastmcp==4.2.10`, exact, in
   `services/api/pyproject.toml`. Everything else is locked by `uv.lock` and
   `pnpm-lock.yaml`.
2. Any upgrade of either package must pass `tests/test_dependency_gate.py`:
   aerospace-mcp's results against the independently derived golden vectors,
   the allowlisted MCP tools still exposed, and the characterized
   error-as-success behavior.

## Why fastmcp 4.2.10 and not upstream's 2.11.3

PyPI's vulnerability data (checked 2026-12-17) lists six advisories for
fastmcp 2.11.3, including CVE-2025-62800, CVE-2025-62801, CVE-2025-69196 and
CVE-2025-64340. Every 2.x release still has unpatched ones (fixed only in
3.2.0). 4.2.10 has none listed. ORBITAL uses fastmcp in-process, so most of
these paths (OAuth proxy, Windows server names) would not be reachable, but
shipping known advisories is not worth it when the current release works:
against fastmcp 4.2.10 and the published aerospace-mcp wheel, upstream's MCP,
schema-contract and orbit test files pass (110 passed and 15 expected failures
marked by upstream; the one failure is an airport name in a data update,
unrelated to MCP).

## Related toolchain pins (web)

- **TypeScript 6.0.3**, not 7.x: `typescript-eslint` and
  `eslint-config-next` support TypeScript `<6.1`.
- **ESLint 9.39.5**, although upstream marks 9.x unsupported:
  `eslint-config-next` 16.5.3 depends on React, import and jsx-a11y plugins
  that declare support up to ESLint 9 only. Revisit when Next's config moves.
- **`openapi-typescript` 7.13.0** declares a TypeScript 5 peer; it generates
  correct types with 6.0.3 (checked by CI's drift check).
- **three.js and React Three Fiber** are not installed yet: they arrive with
  the 3D work in M2, where they are first used and their versions can be
  checked against React 19.3.
