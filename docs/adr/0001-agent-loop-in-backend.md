# 0001: The Claude agent loop runs in our FastAPI backend

- Status: superseded by [0006](0006-research-platform-without-llm.md) (2026-12-20); accepted 2026-12-17
- Applies from: milestone M4

## Context

ORBITAL's assistant answers questions by calling calculation tools that
aerospace-mcp and ORBITAL's own MCP server provide (docs/ARCHITECTURE.md §4-5).
The loop could run in two places:

- **Managed Agents** (Anthropic's default suggestion for agents): Anthropic
  hosts the loop and a per-session container. Beta; bills session runtime on
  top of tokens; keeps session history until deleted.
- **Messages API**, with the loop hosted in our FastAPI service.

## Decision

Host the loop in FastAPI on the Messages API (`claude-opus-5-5`, streaming,
adaptive thinking). The backend acts as the MCP client of both servers through
the MCP bridge, behind a small `AgentRuntime` interface.

## Reasons

- Every tool is a deterministic local function: the hosted sandbox would go
  unused, and custom tools would need an event round-trip with reconnection
  handling that is no simpler than our own loop.
- We control the allowlist, argument validation, error normalization and the
  trace events the UI shows.
- Tokens are the only cost, and we decide what chat history is stored, which
  matters for an educational app that students may use.

## Consequences

- We own the loop (about 150 lines, or the SDK's tool runner), its tests and
  its evals.
- Moving to Managed Agents later is contained to the `AgentRuntime`
  implementation.
