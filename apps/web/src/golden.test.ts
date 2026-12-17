import { golden, parseGolden, withinTolerance } from "@orbital/golden";
import { describe, expect, it } from "vitest";

// M0 proves the shared golden file is readable from TypeScript. M2 adds the
// Kepler animator parity tests against these same vectors.
describe("shared golden vectors", () => {
  it("load with unique ids and the model-card constants", () => {
    const ids = golden.cases.map((c) => c.id);
    expect(new Set(ids).size).toBe(ids.length);
    expect(golden.constants.mu_earth_m3s2).toBe(3.986004418e14);
    expect(golden.constants.r_earth_m).toBe(6378137);
  });

  it("apply each case's tolerance", () => {
    const hohmann = golden.cases.find((c) => c.id === "hohmann-leo300-geo");
    expect(hohmann).toBeDefined();
    const expected = hohmann!.expected!.delta_v_total_ms!;
    expect(withinTolerance(hohmann!, "delta_v_total_ms", expected + 5e-7)).toBe(true);
    expect(withinTolerance(hohmann!, "delta_v_total_ms", expected + 1e-3)).toBe(false);
  });

  it("reject malformed files", () => {
    expect(() => parseGolden({ schema_version: 2 })).toThrow();
    expect(() =>
      parseGolden({
        schema_version: 1,
        constants: {},
        cases: [{ id: "x", kind: "warp_drive", description: "", inputs: {}, source: "" }],
      }),
    ).toThrow(/unknown kind/);
  });
});
