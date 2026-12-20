# 0010: Analysis of real satellites: the sgp4 library, Astropy frames offline, NASA's ISS ephemeris as the check

- Status: accepted (2026-12-20)
- Applies from: milestone R3a (R3 is split; see the roadmap)

## Context

R3 propagates the catalog's GP element sets. The roadmap asked for SGP4
checked against its official verification vectors, Astropy for time scales
and frames with Earth orientation data usable offline, ground tracks and
passes, and an ISS position that agrees with an independent reference to the
accuracy SGP4 claims. R3 as written (also real satellites in the 3D view,
population statistics, and J2, Lambert and the rocket equation) is too large
to land and verify at once.

## Decision

- **R3 is split.** R3a (this record): SGP4, frames, ground tracks, passes,
  the satellite page and the exit check. R3b: real satellites in the 3D view,
  population statistics, and J2 drift, Lambert and the rocket equation.
- **SGP4 is the `sgp4` library** (Vallado's code, pinned exactly), never a
  reimplementation, initialized from the stored OMM fields exactly as
  published. A test runs Vallado's whole verification set through ORBITAL's
  own path (OMM record in, absolute UTC times out).
- **Frames are Astropy's** (pinned exactly): TEME → ITRS with the GMST
  rotation SGP4 is defined with, ITRS → GCRS by IAU 2006/2000A, WGS-84
  geodetic coordinates. Tests reproduce Vallado's published TEME → ITRF and
  TEME → GCRF example.
- **Earth orientation data comes from the bundled `astropy-iers-data`
  package** (IERS finals2000A, measured values and a year of predictions),
  locked in `uv.lock`. Astropy's background downloads are switched off:
  every download ORBITAL makes goes through `orbital.ingest`, within the
  source's rules. Every result names the data's version.
- **Look angles are computed geometrically** in the station's east-north-up
  frame, without refraction, and passes are found by sampling and refining to
  the second. Visibility (sunlight, darkness) is out of scope.
- **NASA's ISS ephemeris is a source** (`nasa-iss`: the public-domain CCSDS
  OEM that NASA's Trajectory Operations and Planning publishes), downloaded
  within conservative rules (once a day). It is fitted from NASA's own
  navigation, independent of the tracking behind GP data, so it is the
  independent reference for the exit check and for
  `orbital analysis validate-iss`.
- **Every result carries its provenance and model**: the element set, its
  epoch and age, the snapshot and download it came from, the propagator,
  the frames, the Earth orientation data and the accuracy to expect.

## Consequences

- The exit criterion is met (SCIENCE.md §6.1): the verification set within
  1.2 cm, Vallado's frame example within 0.29 m (ITRF) and 4 mm (GCRF), and
  the ISS within 0.5–0.7 km RMS of NASA's ephemeris near the element set's
  epoch, growing a few kilometres a day along the track.
- The bundled Earth orientation predictions age. Upgrading
  `astropy-iers-data` (and its lock) refreshes them; their error stays far
  below SGP4's for months.
- Astropy, its Earth orientation data and pyerfa add about 57 MB to the API's environment.
- R3b can draw positions this layer computes in the 3D view, without a
  second SGP4 implementation in the browser.
