# ORBITAL: Physical Model, Assumptions and Validation

This is ORBITAL's **model card**. The `/v1/model-card` endpoint serves
the same content, and the UI shows it behind the ⓘ badge. When the
physics changes, this file changes in the same pull request.

> **Educational use only.** ORBITAL demonstrates idealized orbital
> mechanics. It is not mission-planning, navigation or operations
> software, and its results are not certified for any real spacecraft.

---

## 1. Constants

| Symbol | Value | Source |
|---|---|---|
| μ⊕ (GM of Earth) | 3.986004418 × 10¹⁴ m³ s⁻² | IERS Conventions 2010 |
| R⊕ (equatorial radius) | 6,378,137 m | WGS-84 |
| J2 | 1.08262668 × 10⁻³ | EGM-96 / JGM-3 |
| ω⊕ (rotation rate) | 7.2921159 × 10⁻⁵ rad s⁻¹ | IERS |
| Earth sphere of influence (Laplace) | ≈ 924,500 km | a⊕ (m⊕/m☉)^⅖ |

ORBITAL re-exports these values from `aerospace-mcp` rather than
redefining them, so ORBITAL's own calculations and the library's cannot
disagree.

---

## 2. Assumptions by feature

Each API result carries a `model` block listing the assumptions that
applied. The UI shows them on the result card.

| Feature | Dynamics | Main assumptions | What this ignores (stated to users) |
|---|---|---|---|
| Orbit properties, drawing and animation | Two-body Keplerian | Point-mass Earth; osculating elements are constant. The 3D view's presets (ISS-like, GEO, Molniya, a nominal GPS-like constellation) are textbook orbits, not live satellite positions | J2 precession, drag, Sun and Moon gravity; the Sun's direction (no day/night side is drawn) |
| Hohmann transfer | Two-body, two impulses | Coplanar **circular** initial and final orbits; instantaneous burns at the apsides | Finite burn duration and gravity losses; launch; plane change |
| Bi-elliptic transfer | Two-body, three impulses | As for Hohmann; intermediate apoapsis r_b chosen by the user (r_b ≥ the larger radius); any plane change is combined with the burn at r_b, where the spacecraft is slowest | Same; also, a large r_b leaves Earth's sphere of influence (§3) |
| Plane change | Impulsive rotation of the velocity vector | Burn at a node. `combined_at_apoapsis`: merged with the burn at the transfer's apoapsis (the arrival burn when climbing, the departure burn when descending). `separate`: its own burn on the larger circular orbit. Equal radii: a single burn, Δv = 2 v sin(Δi/2) | The optimal split of the plane change between both burns (a later milestone) |
| Comparison of strategies | As for each strategy | Same central body and constants for all | Operational constraints (eclipses, ground-station passes, launch windows) |
| J2 propagation (later milestone) | Point mass + J2, fixed-step RK4 | ECI frame tied to the IAU-1982 GMST rotation | Higher harmonics, drag, solar radiation pressure, third bodies |
| Ground tracks (later milestone) | Uses J2 propagation | Spherical Earth; geocentric latitude; altitude above the equatorial radius; no precession, nutation or polar motion | At the surface, geodetic latitude differs from geocentric latitude by up to about 0.19° |
| Interplanetary (later milestone) | Patched conic + Lambert | JPL approximate planetary elements (valid 1800–2050); UTC used as the dynamical time scale | Departure and arrival hyperbolas inside each planet's sphere of influence, n-body effects |
| Propellant mass (later milestone) | Tsiolkovsky rocket equation | User-supplied Isp; impulsive Δv | Staging, finite burns, boil-off |

**Transfer geometry.** Both circular orbits share the line of nodes (the
same RAAN Ω). The spacecraft departs at the ascending node (argument of
latitude u = 0) at t = 0, and every burn happens at a node (u = 0° or
180°), so a plane change rotates the orbit about the line of nodes and the
Δv depends only on |Δi|. Reported times run from the first burn to the
last. A bi-elliptic transfer whose r_b equals the larger radius degenerates:
one of its two half-ellipses is that circle, so it matches the Hohmann Δv
but coasts an extra half revolution.

**Frames and time.** The inertial frame is Earth-centered and treated as
J2000/GCRF, without precession or nutation. The Earth's rotation in the 3D
view uses GMST (IAU-1982, Vallado eq. 3-47) evaluated at the scenario's UTC
epoch, with UT1 taken as UTC (|UT1 − UTC| < 0.9 s, under 0.004°). The Earth
is drawn as a sphere of radius R⊕ (its 21 km of oblateness is not drawn),
textured with NASA's Blue Marble. A GEO satellite at r = 42,164 km has a
period 0.5 s shorter than a sidereal day, so it drifts east by about 0.0022°
a day; the 3D view shows exactly that drift. The starfield is decorative,
not a star catalog.

---

## 3. Validity guards

The backend checks every request against these limits and attaches
warnings or errors to the result. Errors are HTTP 422 responses whose `type` is the code below;
notices travel in the result's `model.notices`. The code that applies them
is `services/api/src/orbital/core/validity.py`, and `GET /v1/model-card`
lists them; a test fails if the two disagree.

| Condition | Behavior | Why |
|---|---|---|
| Periapsis altitude < 100 km | **Error** (`below_minimum_altitude`) | The orbit enters the dense atmosphere or hits the surface |
| Periapsis altitude 100–300 km | Warning (`atmospheric_drag`): "drag would decay this orbit; not modeled" | Drag dominates lifetime there |
| Any apoapsis or r_b > 924,500 km (Earth's SOI) | **Error** (`outside_earth_soi`) for Earth-centered two-body results | The Sun's gravity dominates; the model no longer applies |
| Any radius > 200,000 km | Warning (`third_body_perturbations`): "Sun and Moon perturbations are significant; not modeled" | The two-body accuracy degrades well before the SOI |
| A bi-elliptic transfer with r_b at the edge of the SOI needs less Δv than the best two-impulse transfer | Hint (`bi_elliptic_cheaper_available`), with the Δv saved and the flight times | Computed for the actual orbits, not from the r₂/r₁ > 11.94 rule of thumb, so it also covers plane changes and stays inside the SOI |
| Any radius > 290,000 km (lunar perigee minus the Moon's sphere of influence) | Warning (`moon_ignored`): "the Moon's gravity is ignored; this is an Earth-centered ellipse, not a lunar transfer" | Avoids implying a real trans-lunar trajectory |
| Every bi-elliptic result | Info (`bi_elliptic_comparison`): Δv and time against the best two-impulse transfer | The trade-off is the point of the maneuver |
| A separate plane change | Info (`combined_plane_change_cheaper`): what combining would save | Teaching point (§4.3) |
| RK4 energy drift > 10⁻⁶ (relative), from M5 | Warning, with a suggestion to shorten the time step | Integrator health is shown to the user |

---

## 4. Validation

### 4.1 Strategy

1. **Golden vectors** in `packages/golden/*.json`, each with its inputs,
   expected outputs, tolerance and source. Both the Python tests (pytest)
   and the TypeScript animation code (vitest) run against the same
   file.
2. **An independent re-derivation.** For each maneuver, the tests compare
   ORBITAL's result with a second closed-form implementation written
   from the textbook equations, not by calling aerospace-mcp twice.
3. **Property tests** (Hypothesis, over every valid radius, inclination and
   eccentricity): state vectors agree with aerospace-mcp's independent
   implementation; specific energy and angular momentum match the conic;
   each burn's closed-form Δv equals |v_after − v_before| computed from the
   orbits on either side of it; Hohmann Δv is symmetric under swapping r₁
   and r₂; a combined plane change never costs more than a separate one;
   bi-elliptic with r_b at the larger radius equals the best two-impulse Δv;
   drawing samples never turn more than the requested angle.
4. **A parity test for the browser animator.** The TypeScript Kepler
   animator and the backend's `Conic.state_at_time` must both match the
   golden propagation (`packages/golden/propagation.json`) within 1 mm in
   position and 1 µm/s in velocity over 10 revolutions, so satellites stay
   on the orbits the backend draws. Both also match the golden sidereal
   time.
5. **Upgrade gate.** Bumping `aerospace-mcp` or `fastmcp` requires every
   golden vector to pass.

### 4.2 Reference values

These are the golden vectors in `packages/golden/transfers.json`,
derived by `packages/golden/derive.py` from closed forms alone. CI runs
each one against the implementation named in the file: aerospace-mcp for
Hohmann, period and J2 cases, ORBITAL's core for bi-elliptic, plane-change
and validity cases (and the API's Hohmann and period endpoints, which wrap
aerospace-mcp). Unless noted, orbits are circular, the altitude is above
R⊕, and GEO is r = 42,164 km.

| Case | Expected | Check |
|---|---|---|
| Hohmann 300 km → GEO | Δv₁ 2425.730 m/s, Δv₂ 1466.824 m/s, **Σ 3892.554 m/s**, TOF 5.2750 h | Library and closed form agree to < 10⁻¹² m/s |
| Hohmann 420 km → 800 km | Δv₁ 103.398, Δv₂ 102.002, **Σ 205.400 m/s**, TOF 0.8075 h | Agree |
| Hohmann 300 km → r = 384,400 km | Σ 3936.544 m/s, TOF 119.52 h | Agree. Shows the "Moon ignored" warning. |
| Bi-elliptic 300 km → r = 384,400 km, r_b = 2 r₂ | Σ 3803.9 m/s, TOF 39.1 d (Hohmann: 3936.5 m/s, 5.0 d) | Closed form. r_b = 768,800 km is inside the SOI but triggers the perturbation warning. |
| Bi-elliptic, same, r_b = 5 r₂ | Σ 3702.5 m/s, TOF 125.9 d | Closed form. **Must be rejected**: r_b exceeds Earth's SOI. |
| Bi-elliptic crossover (r_b → ∞) | Beats Hohmann when r₂/r₁ > **11.94** | Bisection on the closed form |
| Bi-elliptic beats Hohmann for every r_b > r₂ | When r₂/r₁ > **15.58** | Numerical scan |
| 300 km, i = 28.5° → GEO, i = 0° | Hohmann then a separate plane change at GEO: **5406.2 m/s**. Plane change combined with the apoapsis burn: **4256.0 m/s**. | Closed form |
| The same, descending: GEO, i = 0° → 300 km, i = 28.5° | Same totals; the separate plane change happens at GEO before departure, the combined one with the departure burn | Closed form |
| Hohmann GEO → 300 km | Δv₁ 1466.824, Δv₂ 2425.730 m/s, Σ 3892.554 m/s | aerospace-mcp reports these signed (negative); ORBITAL reports magnitudes |
| Pure plane change of 28.5° at 300 km | **3803.4 m/s** (2 v sin(Δi/2)) | Closed form |
| Bi-elliptic 300 km, i = 28.5° → GEO, r_b = 100,000 km, plane change at r_b | Σ 4401.6 m/s, TOF 43.2 h | Closed form. 146 m/s more than the combined Hohmann. |
| Departure orbit at 90 km | **Must be rejected** (`below_minimum_altitude`) | Validity guard |
| ISS-like orbit, a = R⊕ + 420 km, e = 0.0005 | Period **92.97 min** | Library |
| Kepler motion: ISS-like, GEO and Molniya (e = 0.74) over 10 revolutions | Positions and velocities at 11 instants each (`propagation.json`) | Independent stdlib solver; backend and browser within 1 mm |
| GMST at J2000.0 (2000-01-01 12:00 UTC) | **280.460618°** | IAU-1982 definition |
| GMST at 1992-08-20 12:14 UT1 | **152.578788°** | Vallado Example 3-5 (the derivation reproduces it to 4 × 10⁻⁸°) |
| GEO period | **86,163.57 s** (one sidereal day is 86,164.09 s) | Kepler's third law |
| Same orbit, i = 51.64°, J2, 1 day at 30 s steps | RAAN drift: propagated −4.961°, secular theory −4.947° | Library vs theory. The 0.3% gap comes from osculating vs mean elements, so the tolerance is 1%. |

### 4.3 Teaching moments built into the model

Some of these limits make good teaching material, and the UI should say
so:

- At r₂/r₁ ≈ 57 (LEO to lunar distance), a bi-elliptic transfer with
  r_b = 2 r₂ saves 133 m/s, but takes 39 days instead of 5. A larger r_b
  saves more on paper, yet beyond about 2.4 r₂ it leaves Earth's sphere
  of influence, and solar perturbations matter well before that point.
- Combining the 28.5° plane change with the GEO apoapsis burn saves about
  1.15 km/s. This is why launches to GEO do their plane change at
  apogee.
- A real Hohmann transfer is never exactly impulsive. ORBITAL reports
  impulsive Δv, which is the lower bound for an actual mission.

---

## 5. The satellite catalog (GP data)

The Data page's catalog shows CelesTrak's general perturbations (GP)
element sets, downloaded as OMM CSV (TLE cannot hold catalog numbers above
99999). What they are, and what ORBITAL derives from them:

- **Mean elements for SGP4.** GP element sets are fitted for the SGP4/SDP4
  propagator: mean elements in the TEME frame with WGS-72 constants. They
  are not osculating elements and should only be propagated with SGP4
  (milestone R3); ORBITAL's two-body workbench does not use them.
- **Perigee and apogee** are *mean* heights: SGP4's Brouwer mean
  semi-major axis (the `sgp4` library's own initialization of each element
  set, which recovers it from the published Kozai mean motion) times
  (1 − e) and (1 + e), minus the WGS-72 equatorial radius, 6378.135 km.
  An instantaneous altitude differs by up to some kilometres (J2
  short-period terms, the Earth's flattening), and more as the element set
  ages.
- **Period** is 1440 min over the published mean motion (rev/day), the
  convention of CelesTrak's and Space-Track's catalogs. The period of the
  Brouwer mean motion differs by about 0.01 %.
- **Regimes**, from those mean values: GEO when the mean motion is 0.99 to
  1.01 rev/day and e < 0.01 (inclined geosynchronous orbits included); HEO
  when e ≥ 0.25; LEO when the apogee is below 2,000 km; MEO when the
  perigee is at least 2,000 km and the apogee below 35,786 km; Other for the
  rest (above GEO, or moderately eccentric across regimes). An element set
  SGP4 rejects keeps its elements and has no derived values ("Unknown").
- **Data age** is the time from an element set's epoch to now. SGP4's
  errors grow with it, typically by a few kilometres a day in LEO; the
  table marks sets older than 14 days. Some sets are published ahead of
  their epoch (predictions) and show "in 2.3 h".

**Checked (2026-12-20).** For CelesTrak's active group (16,954 objects),
the derived heights were compared with CelesTrak's own satellite catalog
(SATCAT, whole kilometres). The ISS, GPS satellites and GOES-16 agree to
within 1 km. Over all objects the median difference is 2.0 km for the
perigee and 1.9 km for the apogee, 95 % within 3.7 km. The largest
differences belong to objects being maneuvered (new launches in transfer
orbits, satellites being raised), whose SATCAT entries probably come from
a different element set. Periods agree to 0.03 min for 95 % of objects.

---

## 6. Real satellites: SGP4, frames and passes

The satellite pages (`/satellites/<NORAD id>`) and `orbital analysis`
propagate catalog element sets (§5) with SGP4.

- **Propagator.** The `sgp4` library (2.27): David Vallado's reference
  implementation of SGP4/SDP4, initialized from each OMM element set with
  WGS-72 constants and the "improved" operation mode, as the element sets
  are fitted. ORBITAL does not reimplement SGP4.
- **Frames** (Astropy 8.0.3). SGP4's TEME → ITRS by the GMST (IAU 1982)
  rotation SGP4 is defined with, plus polar motion; ITRS → GCRS by IAU
  2006/2000A precession-nutation. Geodetic coordinates on WGS-84.
- **Earth orientation data** (UT1 − UTC, polar motion): the IERS
  finals2000A file bundled by `astropy-iers-data` (dated 2026-12-14,
  locked in `uv.lock`), measured values followed by a year of predictions
  (to December 2027). Astropy's own background downloads are off: ORBITAL
  downloads only through its rule-checking layer. Updating the package
  updates the data. Beyond the predictions Astropy warns and holds the last
  values, which matters far less than SGP4's own error.
- **Ground tracks** are the sub-satellite points (geodetic latitude and
  longitude, height above the ellipsoid).
- **Passes** over a ground station: the elevation is sampled every 1/150
  of the period (10 s to 2 min), and each rise, set and highest point is
  refined to the second. Elevation is geometric, from the station's local
  east-north-up frame: refraction, which lifts objects near the horizon by
  about 0.5°, is not applied, and "a pass" says nothing about the satellite
  being sunlit or visible to the eye.
- **Accuracy** is SGP4's: about 1 km at the element set's epoch, growing by
  a few kilometres a day, almost all of it along the track (drag). Every
  result names its element set, that set's age and the download it came
  from; the pages mark sets more than 3 days old.

### 6.1 Validation

| Check | Result | Reference |
|---|---|---|
| Vallado's SGP4 verification set, through ORBITAL's own path (OMM record in, absolute UTC times) | 710 states of 32 satellites within **1.2 cm and 0.012 mm/s**; case 33334 (built to trigger error 3) rejected, as by the library | `SGP4-VER.TLE` and `tcppver.out`, shipped with `sgp4` |
| TEME → ITRS, satellite 5 at 2004-04-06 07:51:28.386 UTC | within **0.29 m** (Vallado's Earth orientation values for that day differ slightly from IERS's final ones) | Vallado et al. 2006, "Revisiting Spacetrack Report #3" |
| TEME → GCRS, same state | within **4 mm** and 0.05 mm/s | same |
| Pass times and highest elevations | every rise and set within 1 s, the highest elevation within 0.01°, of a brute-force one-second scan | the same SGP4 and frames, sampled every second |
| ISS position against NASA's own ephemeris (below) | **0.5–0.7 km RMS** within a day before the element set's epoch; 2–3 km a day after; radial 0.1 km, cross-track 0.2 km | NASA JSC Trajectory Operations and Planning, ISS OEM (J2000) |

**The ISS against an independent reference (2026-12-20).** NASA publishes
the ISS's predicted trajectory (a CCSDS OEM in J2000, state vectors every 4
minutes, here created 2026-12-18 16:54 UTC) from its own navigation, not
from the radar and optical tracking behind GP data. ORBITAL compared two
real ISS element sets from CelesTrak with it, in the ephemeris's own
radial / in-track / cross-track frame (EME2000 and GCRS differ by 23 mas,
under 1 m here). For the element set of 2026-12-19 18:30 UTC:

| Element set age (days) | RMS distance (km) | Max (km) | Radial RMS | In-track RMS | Cross-track RMS |
|---|---|---|---|---|---|
| −2 to −1 | 0.48 | 1.33 | 0.14 | 0.43 | 0.18 |
| −1 to 0 | 0.64 | 1.46 | 0.11 | 0.60 | 0.17 |
| 0 to 1 | 2.61 | 5.09 | 0.11 | 2.60 | 0.18 |
| 1 to 2 | 6.27 | 9.05 | 0.13 | 6.26 | 0.29 |
| 2 to 4 | 14.9 | 23.0 | 0.14 | 14.9 | 0.52 |
| 4 to 8 | 49.4 | 77.0 | 0.25 | 49.4 | 0.97 |
| 8 to 16 | 141 | 202 | 1.55 | 141 | 1.59 |

This is the accuracy SGP4 claims: about a kilometre near the epoch, growing
along the track as drag acts differently from the element set's mean drag
term. Some of the late growth is the NASA file's own prediction error (it
is a forecast, too). `orbital analysis validate-iss` repeats the
comparison with the newest data, and a test keeps a real excerpt of both.
