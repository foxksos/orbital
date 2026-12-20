# 0006: ORBITAL is a research platform without an LLM layer

- Status: accepted (2026-12-20)
- Supersedes: [0001](0001-agent-loop-in-backend.md) and
  [0005](0005-assistant-loop-and-bridge.md)

## Context

Milestone M4 added a Claude assistant: an MCP bridge to aerospace-mcp and our
own `orbital-mcp` server, a hand-written agent loop on the Messages API, a chat
panel, and a 44-question eval set. It was tested offline with a scripted Claude
but never run live. Running it needs an Anthropic API key and a paid account.

ORBITAL's goal is an aerospace research and analysis platform. In priority
order, it needs a paper library, an explorer for public aerospace data,
orbital analysis, research visualizations and generated reports. All of these
run on public datasets, downloaded papers and local computation. None of them
needs a language model, and a paid API dependency is not wanted.

## Decision

- Remove the AI layer from `main`: the assistant (agent loop, sessions,
  budgets), the `orbital-mcp` server and MCP bridge, the chat panel, the eval
  set, the shared SSE fixture, and the `anthropic` dependency.
- Keep aerospace-mcp as a pinned computational dependency: ORBITAL calls its
  Python integrations directly. The fastmcp pin stays as well, because
  aerospace-mcp installs fastmcp and the pin avoids its vulnerable 2.x line
  (ADR 0002).
- Every number stays deterministic and traceable to code, data or a cited
  source.

## Where the removed code lives

Removing it rewrote no history. The complete assistant is commit `9f6347e`
on `main` ("Eval: check credentials before the first question"); restore it
with `git checkout 9f6347e -- <paths>`, or check it out whole. A tag
`m4-assistant` for that commit exists in the session that made this change,
but its push was refused there. Pushing it from a normal clone gives the
commit a name:

```bash
git tag -a m4-assistant 9f6347e -m "M4 Claude assistant, archived (ADR 0006)" && git push origin m4-assistant
```

## Consequences

- No API keys, no per-request cost, no data sent to an LLM provider.
- The roadmap is reorganized around the research features (milestones R0–R5
  in docs/ROADMAP.md). The old M5 (advanced mechanics) folds into R3.
- What M4 taught carries over: tools that take human units and return rounded,
  assumption-tagged results; deterministic graders; and offline tests of
  external services against a mock transport.
