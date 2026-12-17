# ORBITAL: Physical Model, Assumptions and Validation

This is ORBITAL's **model card**. The `/v1/model-card` endpoint serves
the same content, the UI shows it behind the ⓘ badge, and the assistant's
system prompt includes it. When the physics changes, this file changes in
the same pull request.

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
redefining them, so the UI and the assistant cannot disagree.

---

## 2. Assumptions by feature

Each API result carries a `model` block listing the assumptions that
applied. The UI shows them on the result card.

| Feature | Dynamics | Main assumptions | What this ignores (stated to users) |
|---|---|---|---|
| Orbit properties, drawing and animation | Two-body Keplerian | Point-mass Earth; osculating elements are constant | J2 precession, drag, Sun and Moon gravity |
| Hohmann transfer | Two-body, two impulses | Coplanar **circular** initial and final orbits; instantaneous burns at the apsides | Finite burn duration and gravity losses; launch; plane change |
| Bi-elliptic transfer | Two-body, three impulses | As for Hohmann; intermediate apoapsis r_b chosen by the user | Same; also, a large r_b leaves Earth's sphere of influence (§3) |
| Plane change | Impulsive rotation of the velocity vector | Burn at the line of nodes; "combined" means the plane change merges with the apoapsis burn | The optimal split of the plane change between both burns (a later milestone) |
| Comparison of strategies | As for each strategy | Same central body and constants for all | Operational constraints (eclipses, ground-station passes, launch windows) |
| J2 propagation (later milestone) | Point mass + J2, fixed-step RK4 | ECI frame tied to the IAU-1982 GMST rotation | Higher harmonics, drag, solar radiation pressure, third bodies |
| Ground tracks (later milestone) | Uses J2 propagation | Spherical Earth; geocentric latitude; altitude above the equatorial radius; no precession, nutation or polar motion | At the surface, geodetic latitude differs from geocentric latitude by up to about 0.19° |
| Interplanetary (later milestone) | Patched conic + Lambert | JPL approximate planetary elements (valid 1800–2050); UTC used as the dynamical time scale | Departure and arrival hyperbolas inside each planet's sphere of influence, n-body effects |
| Propellant mass (later milestone) | Tsiolkovsky rocket equation | User-supplied Isp; impulsive Δv | Staging, finite burns, boil-off |

**Frames and time.** The inertial frame is Earth-centered and treated as
J2000/GCRF, without precession or nutation. The Earth's rotation in the 3D
view uses GMST (IAU-1982) evaluated at the scenario's UTC epoch.

---

## 3. Validity guards

The backend checks every request against these limits and attaches
warnings or errors to the result. The assistant receives the same
messages.

| Condition | Behavior | Why |
|---|---|---|
| Periapsis altitude < 100 km | **Error** | The orbit enters the dense atmosphere or hits the surface |
| Periapsis altitude 100–300 km | Warning: "drag would decay this orbit; not modeled" | Drag dominates lifetime there |
| Any apoapsis or r_b > 924,500 km (Earth's SOI) | **Error** for Earth-centered two-body results | The Sun's gravity dominates; the model no longer applies |
| Apoapsis > 200,000 km | Warning: "Sun and Moon perturbations are significant; not modeled" | The two-body accuracy degrades well before the SOI |
| Hohmann r₂/r₁ > 11.94 | Hint: "a bi-elliptic transfer can use less Δv" | Classical result (§4.2) |
| Transfer to lunar distance | Warning: "the Moon's gravity is ignored; this is an Earth-centered two-body ellipse, not a lunar transfer" | Avoids implying a real trans-lunar trajectory |
| RK4 energy drift > 10⁻⁶ (relative) | Warning, with a suggestion to shorten the time step | Integrator health is shown to the user |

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
3. **Property tests**: elements → state → elements round trips; specific
   energy and angular momentum conserved under two-body propagation;
   Hohmann Δv symmetric under swapping r₁ and r₂; bi-elliptic converging
   to Hohmann as r_b → r₂.
4. **A parity test for the browser animator.** TypeScript Kepler positions
   must match backend samples within 1 m over 10 orbits.
5. **Upgrade gate.** Bumping `aerospace-mcp` or `fastmcp` requires every
   golden vector to pass.

### 4.2 Reference values (already verified)

I computed these during the architecture analysis with the
`aerospace-mcp` 0.2.0 wheel and with independent closed-form code. They
become the first golden vectors. Unless noted, orbits are circular, the
altitude is above R⊕, and GEO is r = 42,164 km.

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
| ISS-like orbit, a = R⊕ + 420 km, e = 0.0005 | Period **92.97 min** | Library |
| Same orbit, i = 51.64°, J2, 1 day at 30 s steps | RAAN drift: propagated −4.961°, secular theory −4.947° | Library vs theory. The 0.3% gap comes from osculating vs mean elements, so the tolerance is 1%. |

### 4.3 Teaching moments built into the model

Some of these limits make good teaching material, and the UI and the
assistant should say so:

- At r₂/r₁ ≈ 57 (LEO to lunar distance), a bi-elliptic transfer with
  r_b = 2 r₂ saves 133 m/s, but takes 39 days instead of 5. A larger r_b
  saves more on paper, yet beyond about 2.4 r₂ it leaves Earth's sphere
  of influence, and solar perturbations matter well before that point.
- Combining the 28.5° plane change with the GEO apoapsis burn saves about
  1.15 km/s. This is why launches to GEO do their plane change at
  apogee.
- A real Hohmann transfer is never exactly impulsive. ORBITAL reports
  impulsive Δv, which is the lower bound for an actual mission.
