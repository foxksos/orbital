/**
 * ORBITAL design tokens: the single source of truth.
 *
 * CSS reads them as custom properties (`tokenStylesheet()`, injected by the
 * root layout); three.js materials will import the same values in M2.
 * `tokens.test.ts` enforces the contrast rules documented next to each group.
 */

/**
 * Categorical slots 1-3 of the validated data-viz palette (dark steps). They
 * pass colorblind separation and contrast as an all-pairs set on canvas and
 * panel, so at most three colored identities share the 3D view; further
 * entities use the neutral series ink plus a text label.
 */
const SERIES = ["#338ced", "#e76624", "#00a888"] as const;

export const color = {
  // Surfaces, darkest to lightest.
  canvas: "#0b0f14",
  panel: "#121a24",
  raised: "#1a2431",

  // Hairlines. `borderSubtle` is decorative; `borderStrong` outlines controls (>= 3:1).
  borderSubtle: "#243040",
  borderStrong: "#66778d",

  // Text inks (>= 4.5:1 on every surface). Text never wears a series or status color.
  textPrimary: "#e8eef5",
  textSecondary: "#a9b6c6",
  textMuted: "#8c9bb0",

  // Interactive accent: links, focus rings, primary actions (>= 4.5:1 on surfaces).
  accent: "#6cb6ff",
  onAccent: "#0b0f14",

  // Identity of orbits and satellites in the 3D view (see SERIES above).
  series1: SERIES[0],
  series2: SERIES[1],
  series3: SERIES[2],
  seriesNeutral: "#a9b6c6",

  // Maneuver roles (M3) reuse the series slots. Burn markers use the primary
  // ink plus a glyph and label, so the view never needs a fourth hue.
  orbitInitial: SERIES[0],
  orbitTarget: SERIES[1],
  orbitTransfer: SERIES[2],
  burn: "#e8eef5",

  // Status: always paired with an icon and a text label, never color alone.
  statusGood: "#0aac23",
  statusWarning: "#fbb315",
  statusSerious: "#f18a59",
  statusCritical: "#dc3c3d",

  // Chart chrome (M3).
  gridline: "#1c2633",
  axis: "#3a4a5e",
} as const;

export const font = {
  sans: '"IBM Plex Sans", system-ui, -apple-system, "Segoe UI", sans-serif',
  mono: '"IBM Plex Mono", ui-monospace, "SFMono-Regular", Menlo, monospace',
} as const;

/** Type scale in px. Readouts use `font.mono` with tabular figures. */
export const fontSize = {
  xs: 12,
  sm: 13,
  md: 14,
  lg: 16,
  xl: 20,
  xxl: 28,
} as const;

/** Spacing scale in px (4 px base). */
export const space = {
  1: 4,
  2: 8,
  3: 12,
  4: 16,
  5: 24,
  6: 32,
  7: 48,
} as const;

export const radius = {
  sm: 4,
  md: 6,
  lg: 10,
} as const;

export type ColorToken = keyof typeof color;

function kebab(name: string): string {
  return name.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`);
}

/** All tokens as CSS custom properties on :root, e.g. `--color-text-primary`. */
export function tokenStylesheet(): string {
  const lines: string[] = [];
  for (const [name, value] of Object.entries(color)) lines.push(`--color-${kebab(name)}: ${value};`);
  for (const [name, value] of Object.entries(font)) lines.push(`--font-${name}: ${value};`);
  for (const [name, value] of Object.entries(fontSize)) lines.push(`--text-${name}: ${value}px;`);
  for (const [name, value] of Object.entries(space)) lines.push(`--space-${name}: ${value}px;`);
  for (const [name, value] of Object.entries(radius)) lines.push(`--radius-${name}: ${value}px;`);
  return `:root{color-scheme:dark;${lines.join("")}}`;
}
