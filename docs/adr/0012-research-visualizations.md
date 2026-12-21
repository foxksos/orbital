# 0012: Research visualizations: the app's own charts on screen, Matplotlib figures from the API

- Status: accepted (2026-12-21)
- Applies from: milestone R4

## Context

R4 asks for scatter, histogram and time-series charts in the existing chart
system (the validated palette, a table view for every chart) and for report
figures drawn with Matplotlib in the same palette. Its exit criterion: every
R2 and R3 view has its chart and table, and its figure export. R5 then
builds reports from recorded inputs and must regenerate them identically,
figures included. The user named Plotly and Matplotlib.

## Decision

- **Charts on screen stay ORBITAL's own components** (SVG, and canvas for
  thousands of points), not Plotly. They already carry the palette, the
  table view, tooltips and keyboard reading that the design rules require.
  Plotly.js (`plotly.js-dist-min` 4.3.1, 6.2 MB unpacked) brings its own
  styling, which would have to be overridden to meet those rules. Figures
  come from the API, so the browser has no export to do.
- **Two chart types join the histogram:** a line chart (a numeric or UTC
  time axis, crosshair, reference lines and marked points) and a scatter
  drawn on canvas with nearest-point hover.
- **Figures are drawn by the API with Matplotlib 3.11.2, pinned exactly**,
  from the same results the JSON endpoints serve. Each charted endpoint has
  a sibling `…/figure` that takes the same parameters, plus `format` (`svg`
  or `png`) and, where one endpoint feeds several charts, `chart`. A figure
  therefore shows the same numbers as the chart on screen, and R5 can draw
  figures from the `orbital` command with no browser.
- **Figures use the light steps of the same validated palette** (`#257de0`,
  `#f47230`, `#00b894`) on white, because reports are read on white pages
  and printed; the app's dark steps (`#338ced`, `#e76624`, `#00a888`) are
  stepped for its dark panels. `packages/golden/palette.json` holds both
  steps of each slot, and both test suites check their colors against it.
  The light slots pass the palette checks for scatter use (all pairs:
  colour-blind ΔE ≥ 12.6, normal vision ≥ 23.0), but slots 2 and 3 are
  under 3:1 on white, so a figure that uses them labels its marks directly.
- **Figures are deterministic.** A fixed SVG hash salt, no creation date and
  text drawn as paths in DejaVu Sans (bundled with Matplotlib) give
  byte-identical files for identical inputs, also across processes. Dense
  point layers are rasterized inside the SVG: 17,000 points take 166 kB
  instead of 1.9 MB. Every figure carries a source line (the data, its
  snapshot and download time, the model), so it explains itself outside the
  app.
- **The ground-track figure draws Natural Earth's 1:110m land** (public
  domain, 127 polygons, bundled as `orbital/figures/data`), not the Blue
  Marble image the web map uses (1.5 MB).
- **Every R2 and R3 view gets a chart, a table and a figure:**

  | View | Chart | Table | Figure |
  |---|---|---|---|
  | Catalog objects (R2) | inclination against mean altitude (scatter, new) | the objects table, and the densest orbits | `/v1/data/scatter/figure` |
  | Population (R3b) | regimes, inclination, mean altitude | each chart's table view | `/v1/data/statistics/figure?chart=…` |
  | Ground track (R3a) | the map; height over time (new) | the track's points | `…/track/figure?chart=map\|height` |
  | Passes (R3a) | highest elevation of each pass (new) | the passes table | `…/passes/figure` |
  | ISS check (R3a, command line) | SGP4 minus NASA's ephemeris over time (new) | the printed comparison | `orbital analysis validate-iss --figure` |
  | J2 drift (R3b) | the rates against inclination at this orbit's size (new) | the rates table, and the curves | `…/drift/figure` |
  | Lambert transfer (R3b) | Δv against flight time | its table view | `…/transfer/figure` |

- **Not charted:** the 3D view (a scene; its satellites' numbers are on
  their satellite pages, which have figures), a satellite's "Now" readout
  (six numbers, not a chart), and the source cards and download log
  (records, shown as tables). The M3 Transfers page keeps its charts and
  table views without figures: its inputs are a scenario rather than a
  dataset, and R5 reports on R1–R3 data.

## Consequences

- The API gains Matplotlib and its dependencies (Pillow, fontTools,
  kiwisolver, contourpy, cycler, pyparsing). PyPI listed no advisories for
  them on 2026-12-21. ORBITAL only writes images, never parses them.
- A figure renders on request: on the 16,954-object snapshot, 81 figures
  took 155 ms at the median and 0.73 s at most, 127 kB at the median.
- The browser chart and the figure are two drawings of one result. Tests
  check that each figure shows the served numbers (counts, the best Δv,
  the rates), not that the pictures match.
- A Matplotlib upgrade changes figure bytes, so it is pinned exactly like
  the other computational dependencies (ADR 0002); R5's reports will
  record the version.
