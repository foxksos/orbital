# 0009: The satellite catalog: CelesTrak snapshots, SGP4-derived values, scheduled refresh

- Status: accepted (2026-12-20)
- Applies from: milestone R2

## Context

R2 makes public orbital data browsable: CelesTrak's general perturbations
(GP) groups, from the active-satellite catalog (about 17,000 objects in
December 2026) to small groups such as space stations. The constraints:

- **CelesTrak's rules** (ADR 0007): one download per group per 2-hour
  update, stop after 301/403/404, pause after server errors.
- **GP elements are SGP4 mean elements**, not osculating ones. Heights and
  periods derived from them must say so, and should agree with CelesTrak's
  own catalog.
- **Provenance.** The roadmap's exit criterion is that every row traces to
  a logged download.
- **Scheduled ingestion** should follow CelesTrak's update cycle without
  filling the download log with refusals or local copies.

## Decision

- **OMM CSV**, never TLE: TLE cannot hold catalog numbers above 99999, and
  CelesTrak recommends CSV for size.
- **Groups come from CelesTrak's own index** (46 groups, read 2026-12-20);
  "analyst" objects, tracked but not identified, are left out. A group is
  only ever downloaded from the URL ORBITAL builds for it.
- **A snapshot per distinct download.** A group's download is kept once per
  content checksum: CelesTrak's unchanged file, or the local copy served
  within the 2-hour window, is the same snapshot. Each snapshot names the
  download that first brought its content (`fetch_id`), and every element
  set belongs to one snapshot. Each group keeps its newest 12 snapshots (a
  day of updates); older ones are dropped with their downloaded files,
  while the download log keeps its record of them.
- **Derived values come from SGP4 itself.** The `sgp4` library (Vallado's
  reference implementation, MIT, pinned exactly per ADR 0002) initializes
  each element set; its Brouwer mean semi-major axis gives the mean perigee
  and apogee heights (WGS-72). The period follows the catalogs' convention,
  1440 / mean motion. Regimes are fixed rules on those values (SCIENCE.md
  §5). An element set SGP4 rejects is kept, without derived values.
- **The API refreshes tracked groups on schedule.** A background thread in
  the API process looks every 5 minutes for tracked groups whose next
  download CelesTrak's rules allow, and downloads only those, one at a
  time, through the download layer (one lock per source in the process).
  It never asks for a download the rules would refuse or answer locally.
  `ORBITAL_AUTO_REFRESH=0` turns it off; `orbital data refresh` does the
  same from cron. Tracking is the user's explicit choice, per group.
- **Exports carry provenance on every row**: group, snapshot, download id,
  download time, source URL, SHA-256 of the downloaded file, and how the
  derived values were computed.

## Consequences

- The exit check met the roadmap: the active catalog (16,954 objects) is
  browsable, filterable and exportable, and every row of the export names
  download #1, whose file checksum matches. Derived heights agree with
  CelesTrak's SATCAT to a median of 2 km (SCIENCE.md §5).
- Storage: an active-group snapshot is about 17,000 rows and a 2.5 MB
  file; with 12 kept per tracked group, a scheduled active group holds
  about 30 MB of files and 200,000 rows.
- The scheduler lives in the API process. Several API workers would each
  run one; ORBITAL runs a single worker. The CLI and the API downloading
  the same group in the same instant could both pass the pacing check (as
  noted in ADR 0008); the freshness rule still holds, since both read it
  from the log.
- R3 propagates these element sets with the same `sgp4` library, so the
  derived values and the propagation share one implementation.
