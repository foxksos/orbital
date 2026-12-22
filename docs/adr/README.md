# Architecture decision records

Short records of decisions that shape ORBITAL, with the context and evidence
behind them. A decision changes through a new record that supersedes the old.

| # | Decision | Status |
|---|---|---|
| [0001](0001-agent-loop-in-backend.md) | The Claude agent loop runs in our FastAPI backend (Messages API) | Superseded by 0006 |
| [0002](0002-dependency-pins.md) | Exact pins for the computational stack; fastmcp 4.2.10 over upstream's 2.11.3 | Accepted |
| [0003](0003-same-origin-api-proxy.md) | The browser reaches the API through a same-origin Next.js proxy | Accepted |
| [0004](0004-3d-stack.md) | 3D stack (React Three Fiber without drei), frame loop, Earth imagery | Accepted |
| [0005](0005-assistant-loop-and-bridge.md) | The assistant's loop is hand-written, with our own MCP bridge and LLM-shaped tools | Superseded by 0006 |
| [0006](0006-research-platform-without-llm.md) | ORBITAL is a research platform without an LLM layer; the assistant is archived at `9f6347e` | Accepted |
| [0007](0007-local-storage-and-source-rules.md) | Local SQLite storage; source rules enforced in one download layer, from the download log | Accepted; amended by 0008 |
| [0008](0008-paper-library.md) | The paper library: pypdf extraction, source metadata over guesses, downloads from the API only on an explicit request, licenses stored per paper | Accepted |
| [0009](0009-satellite-catalog.md) | The satellite catalog: CelesTrak OMM snapshots per download, SGP4-derived heights, scheduled refresh of tracked groups, provenance on every exported row | Accepted |
| [0010](0010-sgp4-analysis.md) | Real-satellite analysis: the sgp4 library, Astropy frames with bundled Earth orientation data (no background downloads), NASA's ISS ephemeris as the independent check; R3 split into R3a and R3b | Accepted |
| [0011](0011-real-satellites-in-3d-and-orbit-tools.md) | Real satellites in the 3D view: the API samples SGP4 (with dr/dt, not SGP4's velocity) and the browser interpolates, in TEME; statistics from the table's own rows; closed-form J2 beside SGP4's rates; aerospace-mcp's Lambert; the rocket equation behind the API | Accepted |
| [0012](0012-research-visualizations.md) | Research visualizations: the app's own charts (a line chart and a canvas scatter join the histogram), report figures drawn by the API with Matplotlib from the same results, in the light steps of the same palette, deterministic; a chart, table and figure for every R2 and R3 view | Accepted |
| [0013](0013-reproducible-reports.md) | Research reports carry their own inputs (element sets, provenance, citations, a fixed time) and are always built from them, through the API's own functions over a private database; `orbital report check` compares every byte | Accepted |
| [0014](0014-private-server-deployment.md) | One person's server: Caddy adds HTTPS and a login in front of the whole app, the API is on its own network, containers are read-only, and backups come from the app | Accepted |
