/**
 * Physical constants for the browser animator. They must equal the backend's
 * (aerospace-mcp's), which constants.test.ts checks against the golden files.
 */

/** Earth's gravitational parameter, m³ s⁻² (IERS Conventions 2010). */
export const MU_EARTH_M3S2 = 3.986004418e14;
/** Earth's equatorial radius, m (WGS-84). */
export const R_EARTH_M = 6_378_137;

export const TWO_PI = 2 * Math.PI;
export const DEG = Math.PI / 180;
