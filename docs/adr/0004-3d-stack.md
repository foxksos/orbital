# 0004: 3D stack and Earth imagery

- Status: accepted (2026-12-18)

## Decisions

1. **React Three Fiber 9.8.2 over three.js 0.187.0, without drei.** The
   viewer needs camera controls and constant-width lines, which three.js's
   own add-ons provide (`OrbitControls`, `Line2`). drei would add about 20
   dependencies (including MediaPipe and HLS players) for those two things.
   Labels are a small HTML overlay that the frame loop positions.
2. **One frame loop owns time.** `src/viewer/Scene.tsx` advances the clock,
   then rotates the Earth and places satellites, the floating origin and
   labels. Everything drawn in a frame belongs to the same instant.
3. **Lines from the backend, motion in the browser.** Orbit polylines come
   from `/v1/orbits/sample`; satellites move by the TypeScript Kepler
   animator. Both are tested against the same golden propagation, so
   satellites stay on their drawn orbits.
4. **A light at the camera.** Shading shows the Earth's shape without a
   day/night side, because the Sun's direction is not modeled yet.
5. **NASA Blue Marble from the npm registry.** NASA's image host was not
   reachable from the build environment. The image was taken from the
   `three-globe` package (MIT), identified visually as the Blue Marble
   topography/bathymetry product; provenance is in
   `apps/web/public/textures/README.md`.
6. **WebGL in tests runs in software.** Playwright launches Chromium with
   SwiftShader, so end-to-end tests run on machines without a GPU. Frame
   rates measured that way do not stand in for a GPU's.

## Consequences

- React's compiler-oriented lint rules (`react-hooks/immutability`,
  `react-hooks/refs`) are off for `src/viewer/**` only, where mutating
  three.js objects in the frame loop is the intended pattern.
- The generated API types use `--default-non-nullable false`, so request
  fields that have defaults on the server are optional in TypeScript.
