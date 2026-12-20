# 0005: The assistant's loop is written by hand, with our own MCP bridge

- Status: superseded by [0006](0006-research-platform-without-llm.md) (2026-12-20); accepted 2026-12-18. The code is at commit `9f6347e`.
- Applies from: milestone M4
- Builds on: [0001](0001-agent-loop-in-backend.md) (the loop runs in FastAPI on
  the Messages API)

## Context

ADR 0001 put the agent loop in our backend. That still left two choices:

1. **The loop.** The Anthropic SDK's tool runner runs the request → tool →
   request cycle for us. A hand-written loop is the other option.
2. **The MCP connection.** The SDK has helpers that turn MCP tools into
   tool-runner tools. The other option is our own thin client of the two
   in-process servers.

Both choices depend on what ORBITAL needs from each tool call:

- A **trace event** for every call (arguments, result, duration), streamed to
  the browser as it happens, so the UI can show the calculation trace that the
  "numbers come from tools" rule depends on.
- **Error normalization.** aerospace-mcp reports failures as successful
  results with text such as `"Error: unknown unit 'parsec'"`
  (docs/ARCHITECTURE.md §1.3, measured again in M4).
- **Strict re-parsing of streamed tool inputs.** With
  `eager_input_streaming` the API does not validate tool inputs, and the SDK's
  tolerant parser reads `{"target_altitude_km": 357` (cut from 35786) as a
  complete object. A test shows this (`test_silently_truncated_input_is_never_run`).
- **An append-only history** with whole-turn rollback. A failed turn
  (refusal, API error, too many rounds, a client that disconnects) is removed
  in one piece, so earlier thinking blocks stay valid and the prompt cache
  stays warm.
- **Fallback handling.** After a refusal fallback mid-output, the declined
  attempt's thinking and tool-use blocks must not be echoed or run.

## Decision

- **A hand-written loop** (`orbital/assistant/runtime.py`, about 300 lines
  including accounting and the trace). The tool runner's per-turn hooks could
  cover part of this, but not rollback of a whole turn, the strict re-parse of
  each input before it runs, or one trace event per call in arrival order.
  The SDK documentation recommends a manual loop for custom logging and
  conditional execution.
- **Our own MCP bridge** (`orbital/assistant/bridge.py`): one in-memory
  FastMCP client per server for each turn. It adds per-server allowlists that
  fail at startup if a tool is missing, tool definitions built once in sorted
  order, adapters that give loose upstream tools strict schemas, a JSON-only
  rule for results, timeouts and a size cap.
- **Tools built for a language model** (`orbital/mcp_server`): altitudes in
  km, values rounded to the precision the UI shows, assumptions attached, and
  differences from the best strategy precomputed, so an answer never needs
  arithmetic. From aerospace-mcp, the assistant gets only `convert_units` and
  `state_vector_to_elements` (with a strict argument model). Upstream's
  `hohmann_transfer` stays hidden: ours adds validity notices and reports Δv
  magnitudes. J2, ground tracks, rendezvous and Lambert arrive in M5 with
  their assumptions and golden tests.

Request settings (docs/ARCHITECTURE.md §5): `claude-opus-5-5`, adaptive
thinking with the default (omitted) display, effort `medium` set explicitly,
`tool_choice` auto, no `strict` tool schemas (our schemas carry numeric bounds
that strict mode does not support; the MCP servers validate every argument),
automatic prompt caching, and server-side refusal fallbacks
(`fallbacks: "default"`). Progress-update thinking (`display: "updates"`) was
left out because a fallback model may not accept it.

## Consequences

- We own the loop's tests. `tests/fake_claude.py` drives the real SDK client
  over a mock HTTP transport with scripted SSE, so refusals, fallbacks,
  truncation, API errors and the round cap are tested without network access.
- The SSE event shapes are a contract with the browser that OpenAPI cannot
  describe. `packages/golden/assistant-stream.sse` pins them on both sides.
- The SDK is held to its 2.x line (`anthropic>=2.23,<3`, exact version in
  `uv.lock`). A major upgrade is reviewed like aerospace-mcp's
  ([ADR 0002](0002-dependency-pins.md)): the offline loop tests exercise the
  real client, so they catch most breaking changes.
- Moving to the tool runner later would mean giving up the strict re-parse
  of streamed inputs or turning eager streaming off. The `AgentRuntime` seam
  from ADR 0001 still contains a move to Managed Agents.
