import palette from "@orbital/golden/palette.json" with { type: "json" };
import { describe, expect, it } from "vitest";
import { contrastRatio, relativeLuminance } from "./contrast";
import { color, tokenStylesheet, type ColorToken } from "./tokens";

const surfaces: ColorToken[] = ["canvas", "panel", "raised"];

// WCAG 2.2 AA: 4.5:1 for normal text (1.4.3), 3:1 for UI components and
// graphical objects (1.4.11).
const TEXT = 4.5;
const NON_TEXT = 3;

function expectContrast(fg: ColorToken, bg: ColorToken, min: number) {
  const ratio = contrastRatio(color[fg], color[bg]);
  expect(ratio, `${fg} on ${bg} is ${ratio.toFixed(2)}:1, needs ${min}:1`).toBeGreaterThanOrEqual(
    min,
  );
}

describe("contrast math", () => {
  it("matches WCAG reference values", () => {
    expect(relativeLuminance("#ffffff")).toBeCloseTo(1, 10);
    expect(relativeLuminance("#000000")).toBe(0);
    expect(contrastRatio("#ffffff", "#000000")).toBeCloseTo(21, 10);
    expect(contrastRatio("#777777", "#ffffff")).toBeCloseTo(4.48, 2);
  });

  it("rejects malformed colors", () => {
    expect(() => relativeLuminance("#fff")).toThrow();
  });
});

describe("design tokens", () => {
  it("surfaces get lighter in order", () => {
    const lum = surfaces.map((s) => relativeLuminance(color[s]));
    expect(lum).toEqual([...lum].sort((a, b) => a - b));
  });

  it.each(surfaces)("text inks and the accent are legible on %s", (surface) => {
    for (const ink of ["textPrimary", "textSecondary", "textMuted", "accent"] as const) {
      expectContrast(ink, surface, TEXT);
    }
  });

  it("text on the accent is legible", () => {
    expectContrast("onAccent", "accent", TEXT);
  });

  it.each(["canvas", "panel"] as const)("orbit and burn marks stand out on %s", (surface) => {
    for (const mark of [
      "orbitInitial",
      "orbitTarget",
      "orbitTransfer",
      "burn",
      "series1",
      "series2",
      "series3",
      "seriesNeutral",
    ] as const) {
      expectContrast(mark, surface, NON_TEXT);
    }
  });

  it.each(["panel", "raised"] as const)("status glyphs and control borders stand out on %s", (s) => {
    for (const mark of [
      "statusGood",
      "statusWarning",
      "statusSerious",
      "statusCritical",
      "borderStrong",
    ] as const) {
      expectContrast(mark, s, NON_TEXT);
    }
  });

  it("orbit identities are three distinct colors, none reused as a status color", () => {
    const orbits = [color.orbitInitial, color.orbitTarget, color.orbitTransfer];
    const statuses = [color.statusGood, color.statusWarning, color.statusSerious, color.statusCritical];
    expect(new Set(orbits).size).toBe(3);
    for (const orbit of orbits) expect(statuses).not.toContain(orbit);
  });

  it("exposes every color as a CSS custom property", () => {
    const css = tokenStylesheet();
    expect(css).toContain("--color-text-primary: #e8eef5;");
    expect(css).toContain("--color-orbit-transfer: #00a888;");
    expect(css).toContain("--space-4: 16px;");
    for (const value of Object.values(color)) expect(css).toContain(value);
    expect(css).toContain("--color-series-neutral: #a9b6c6;");
  });
});

describe("the shared palette", () => {
  it("is the dark step of each slot the report figures draw in its light step", () => {
    expect([color.series1, color.series2, color.series3]).toEqual(palette.categorical.map((slot) => slot.dark));
  });
});
