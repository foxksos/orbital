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
| g0 (standard gravity) | 9.80665 m s⁻² | CGPM 1901 (exact) |

ORBITAL re-exports μ⊕, R⊕, J2 and ω⊕ from `aerospace-mcp` rather than
redefining them, so ORBITAL's own calculations and the library's cannot
disagree. g0 is a definition: it turns a specific impulse in seconds into
an exhaust velocity, and is not the gravity anywhere. Catalog satellites use
SGP4's own WGS-72 constants inside SGP4 (§6).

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
| Real satellites (satellite pages, 3D view) | SGP4 (§6) | Catalog element sets; frames by Astropy; the 3D view interpolates the API's SGP4 samples (§6.2) | What SGP4 leaves out; it is accurate to about 1 km at the epoch, a few km more each day |
| Population statistics | Counts | Mean elements of one snapshot, filtered as the table (§7) | Objects CelesTrak does not publish (most debris is in other groups) |
| J2 drift of catalog orbits | First-order secular J2 rates (closed form) | Mean elements; next to SGP4's own rates, which add J2² and J4 (§8) | Short-period oscillations; the Sun and Moon (significant beyond GEO) |
| Transfers between catalog satellites | Two-body Lambert arcs (Izzo) between SGP4 positions | Two impulses; up to 3 whole turns; TEME taken as inertial over the flight (§9) | J2 and drag on the arc; phasing and course corrections |
| Propellant | Tsiolkovsky's rocket equation | User's mass and Isp; impulsive burns; one stage (§10) | Gravity losses of finite burns, staging, margins and boil-off |
| Interplanetary (later milestone) | Patched conic + Lambert | JPL approximate planetary elements (valid 1800–2050); UTC used as the dynamical time scale | Departure and arrival hyperbolas inside each planet's sphere of influence, n-body effects |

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
| Δv / (Isp g0) above 50 (a mass ratio beyond e^50) | **Error** (`mass_ratio_out_of_range`), on the specific impulse | No rocket reaches it; usually an Isp in the wrong unit (§10) |
| Propellant over 90 % of the starting mass | Warning (`beyond_one_stage`) | More than one stage carries (§10) |
| Specific impulse above 1,000 s | Warning (`low_thrust`): electric propulsion is too gentle for impulsive burns | A low-thrust spiral needs more Δv than an impulsive transfer (§10) |
| RK4 energy drift > 10⁻⁶ (relative), for a future numerical propagator | Warning, with a suggestion to shorten the time step | Integrator health is shown to the user |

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
comparison with the newest data, and a test keeps a real excerpt of both;
`--figure` draws it, one panel per direction on its own scale: the in-track
difference grows a hundred times larger than the others, and the radial and
cross-track ones swing once an orbit, growing to about ±3 km in two weeks.

### 6.2 Real satellites in the 3D view

The 3D view animates catalog satellites (`/?sats=25544,20580`, or "Show in
the 3D view" on a satellite page) without an SGP4 of its own:

- **Samples.** `GET /v1/analysis/satellites/{norad}/ephemeris` samples SGP4
  for the clock's window plus half an orbit each side (so the orbit around
  any instant can be drawn). The step is a fiftieth of a turn at the
  orbit's fastest angular rate, at perigee (the mean motion times
  √(1 + e)/(1 − e)^1.5), shortened by (6,800 km / perigee radius)^¼ for
  high perigees, between 30 s and 10 min, in whole milliseconds (the
  precision the API serves times to, so no sample is served off its real
  time): an ISS ephemeris has a sample every 111.335 s, a geostationary one
  every 10 min.
- **Rates, not SGP4's velocities.** Each sample carries the time
  derivative of SGP4's positions (central difference, ±0.5 s). SGP4's
  velocity output is not exactly that derivative: measured, 0.02 m/s for
  the ISS, 0.05 m/s at GEO, 1.4 m/s for a Molniya orbit and 14 m/s for a
  TESS-like one, whose lunar-solar terms SDP4 leaves out of the velocity.
  With SGP4's velocities, cubic Hermite interpolation of the TESS-like
  orbit was 811 m off a quarter of the way into an interval, while at the
  midpoints, where the mismatch cancels, it looked fine (3.6 m).
- **Interpolation.** The browser interpolates positions and rates with
  cubic Hermite polynomials. Every ephemeris reports its own error, against
  SGP4 at three points in every interval after rounding to the metre:
  4.1–5.2 m for eight real satellites from the ISS to MMS 3 (perigee
  17,500 km, e = 0.82), 1.0 m at GEO. Gaps (where SGP4 fails) are not
  bridged: the satellite is not drawn there.
- **Placement.** The 3D view draws in SGP4's TEME frame, whose Earth turns
  by GMST (IAU 1982) about its z axis, exactly how TEME relates to the
  Earth, so positions need no further rotation. The browser takes UT1 = UTC
  and leaves out polar motion; readouts are WGS-84 geodetic.
- **Labels.** Each real satellite is labeled with its name, "SGP4" and its
  element set's age at the displayed time; overlapping labels give way to
  the selected satellite's.

| Check | Result | Reference |
|---|---|---|
| The browser's interpolation and Earth orientation against the backend (`packages/golden/satellite_parity.json`: an ISS ephemeris and 27 times between samples) | TEME within **5.2 m** of SGP4; latitude within 0.0001°, longitude 0.0005°, height 4.8 m of Astropy's full TEME → ITRS → WGS-84; **55 m** on the ground | the file is generated by the backend; CI fails if it is stale |
| The 3D view's readouts against the satellite pages' position (`/state`), real data (2026-12-21) | 8 satellites (ISS, HST, Tianhe, NAVSTAR 43, INTELSAT 10-02, MERIDIAN 8, THEMIS E, MMS 3) at 4 times over 56 h: **all 32 agree** to the displayed digits (0.0053° and 0.05 km, the rounding of 0.01° and 0.1 km) | the API's SGP4 and Astropy |

---

## 7. Population statistics

The Data page's Population view (`GET /v1/data/statistics`) counts the
element sets of a snapshot that pass the table's filters:

- **Regimes** as in §5, every one listed, zeros included.
- **Mean altitude**, (perigee + apogee) / 2: the semi-major axis less the
  WGS-72 equatorial radius, from SGP4's mean elements. For an eccentric
  orbit it is not where the object spends its time. Two views: low orbits
  (100–2,000 km in 25-km bins) and all orbits (100 km to 1,000,000 km, ten
  logarithmic bins per decade, counts on a log scale).
- **Inclination** in 2° bins from 0° to 180°.
- **Element set age**: how many are older than 3 days.

An object outside a histogram's bins is counted apart (below, above, no
value), never dropped, so every view adds up to the table's total.

**Inclination against mean altitude** (`GET /v1/data/scatter`): every
object of the same filtered view with a mean orbit, one dot each, and the
most crowded cells of the same bins (25 km × 2° for low orbits; ten
altitude bins a decade × 2° for all), counted from unrounded values. On the
snapshot below, the most crowded low cell is 450–475 km at 52–54° (3,769
objects), then 475–500 km at 42–44° (3,153) and 450–475 km at 96–98°
(1,631, sun-synchronous).

**Exit check (2026-12-21).** On the real active-satellites snapshot
(16,954 objects, downloaded 2026-12-20), nine views (all; each regime; a
name search; inclination 96–100°; mean altitude 19,000–24,000 km;
element sets under a day old) gave totals, regime sums and histogram sums
identical to the table's counts, and the regime counts equal the catalog's
own. That snapshot: LEO 16,160 (95.3 %), GEO 555, MEO 180, HEO 44, other
15; median mean altitude 473 km; the most crowded inclinations 52–54°
(5,095), 42–44° (3,615) and 96–98° (3,466, sun-synchronous).

---

## 8. J2 drift

Earth's equatorial bulge turns an orbit's plane and its ellipse slowly and
steadily. The satellite pages give the first-order secular rates of the
mean elements (Vallado, *Fundamentals of Astrodynamics and Applications*,
ch. 9; Curtis, *Orbital Mechanics for Engineering Students*, §4.7), with
p = a(1 − e²) and k = n J2 (R⊕/p)²:

- node: dΩ/dt = −(3/2) k cos i (west for prograde orbits, east for
  retrograde);
- perigee: dω/dt = (3/4) k (5 cos² i − 1), zero at the critical
  inclinations 63.43° and 116.57°;
- mean anomaly: n [1 + (3/4) J2 (R⊕/p)² √(1 − e²)(3 cos² i − 1)];
- sun-synchronous inclination: cos i = −(2/3) Ω̇☉ / k, with Ω̇☉ = 360° a
  tropical year; none beyond about 12,350 km (circular);
- a rate slower than 10⁻⁶ °/day (a turn in a million years) stands still:
  a polar orbit's node, a perigee at the critical inclination;
- the node's **mean local time**: UT + (Ω − GMST)/15 h at the element
  set's epoch (TEME's x axis is the mean equinox, from which GMST is
  measured), and its drift (Ω̇ − Ω̇☉)/15 h a day.

Beside them, SGP4's own secular rates (`nodedot`, `argpdot`), which add J2²
and J4 terms. The same closed form at the orbit's mean a and e for every
inclination from 0° to 180° (1° apart) is drawn beside the table: the node
curve meets the Sun's rate at the sun-synchronous inclination, and the
perigee curve crosses zero at the critical ones (tests interpolate the
served curves to both, within 0.01 and 0.02 °/day). For deep-space orbits (periods of 225 min or more) SGP4 also
applies the Sun and Moon, which neither rate includes.

| Check | Result | Reference |
|---|---|---|
| Golden values: ISS-like, GPS-like, Molniya at the critical inclination, retrograde, sun-synchronous at 800 km | to 10⁻⁹ (relative) | `packages/golden/derive.py`, independent closed forms |
| Commonly quoted values | 800-km sun-synchronous inclination **98.603°** (98.6°); ISS node −4.95°/day, a turn in 72.8 days; critical inclination 63.4349° | textbook figures (Vallado ch. 9) |
| SGP4's secular rates (an independent implementation), 7 orbits from the ISS to MMS 3 | node within **0.24 %**, perigee within **0.01°/day** | `sgp4` 2.27 |
| Sun-synchronous satellites, real element sets (2026-12-20) | Sentinel-2A: descending node at **10:30** mean local time, drift 0.0 min/day; Landsat 8: **10:13** | ESA: 10:30; USGS: 10:00 ± 15 min |

---

## 9. Transfers between catalog satellites (Lambert)

A satellite page's transfer section (`GET /v1/analysis/satellites/{norad}/transfer?to=…`)
sweeps the time of flight. For each flight time, the departing satellite's
SGP4 state at departure and the target's at arrival define Lambert's
problem; aerospace-mcp solves it natively with Izzo's algorithm (CMDA
2015). The arc turns the way the departing satellite moves, judged by its
angular momentum (a sun-synchronous orbit is retrograde; a polar one turns
neither way about the Earth's axis, and judging by that axis sent arcs the
wrong way round, at tens of km/s); of the direct arc and those making 1 to
3 whole turns first (both branches), the one needing the least Δv is
kept. The Δv is the change of velocity at each end. Arcs whose lowest
point is below 100 km would meet the atmosphere: they are shown dashed and
never chosen as the best. The arcs are two-body and TEME is taken as
inertial over the flight: a first estimate, which J2 and drag change over
hours.

| Check | Result | Reference |
|---|---|---|
| Vallado Example 7-5 | v1 and v2 within 0.05 m/s of the printed values | Vallado, 4th ed. |
| Curtis Example 5.2 (μ = 398,600 km³ s⁻²) | within the four printed figures | Curtis, *Orbital Mechanics for Engineering Students* |
| Every arc, propagated by Lagrange's f and g (independent of the solver), direct and 1–2 turns | lands within **1 m** of the target position | Kepler's equation |
| A coplanar near-Hohmann geometry, prograde and retrograde | within 2 % of Hohmann's two tangent burns | closed form |
| Near-polar chasers (i = 85° to 95°), a target 5° of RAAN away | the arc turns with the chaser, under 1 km/s | the solver run both ways |

Example (real data, 2026-12-21): Sentinel-2A to Landsat 8, both
sun-synchronous, needs 942 m/s (343 + 599) arriving after 3.3 h with one
whole turn; the ISS and Tianhe are in planes far apart, and reaching one
from the other costs over 12 km/s.

---

## 10. The rocket equation

The Transfers page turns the selected strategy's burns into propellant
(`POST /v1/maneuvers/propellant`): burn after burn,
m_after = m_before exp(−Δv / (Isp g0)) (Curtis ch. 11; Sutton and Biblarz,
*Rocket Propulsion Elements*, ch. 4). The mass given is either the mass after the last burn (delivered:
the propellant to carry is found) or before the first. Warnings: more than
90 % propellant (`beyond_one_stage`), and an Isp above 1,000 s
(`low_thrust`: electric thrusters cannot make impulsive burns, and a
low-thrust spiral needs more Δv). A total Δv above 50 exhaust velocities
(a mass ratio beyond e^50) is refused on the Isp field
(`mass_ratio_out_of_range`): no rocket reaches it, and a few hundred
exhaust velocities more would overflow the arithmetic.

| Check | Result | Reference |
|---|---|---|
| Golden values: the Hohmann transfer 300 km → GEO delivering 1,000 kg at 320 s (3,457 kg at the start, 2,457 kg of propellant); three burns from 2,000 kg at 220 s | to 10⁻⁹ (relative) | `packages/golden/derive.py` |
| Identities | Δv equal to the exhaust velocity leaves 1/e of the mass; splitting a burn changes nothing; start and final masses round-trip | Tsiolkovsky |

