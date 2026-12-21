import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { barPath, binAt, HistogramChart, powersOfTen } from "./HistogramChart";

describe("histogram helpers", () => {
  it("finds the bin under the pointer", () => {
    expect(binAt([10, 20, 30], 15)).toBe(0);
    expect(binAt([10, 20, 30], 20)).toBe(1);
    expect(binAt([10, 20, 30], 30)).toBeNull();
    expect(binAt([10, 20, 30], 5)).toBeNull();
  });

  it("ticks a log count axis at powers of ten", () => {
    expect(powersOfTen(10_542)).toEqual([1, 10, 100, 1_000, 10_000]);
    expect(powersOfTen(1)).toEqual([1]);
  });

  it("rounds only a bar's top, and never more than it can hold", () => {
    expect(barPath(0, 10, 100, 50)).toBe("M0,100V54Q0,50 4,50H6Q10,50 10,54V100Z");
    expect(barPath(0, 2, 100, 99)).toBe("M0,100V100Q0,99 1,99H1Q2,99 2,100V100Z");
  });
});

describe("HistogramChart", () => {
  beforeEach(() =>
    vi.stubGlobal(
      "ResizeObserver",
      class {
        observe() {}
        unobserve() {}
        disconnect() {}
      },
    ),
  );
  afterEach(() => vi.unstubAllGlobals());

  it("reads bins with the arrow keys and lists them, with what falls outside, as a table", () => {
    render(
      <HistogramChart
        title="Mean altitude"
        caption="test"
        edges={[100, 200, 300]}
        counts={[3, 0]}
        xScale="linear"
        xTicks={[100, 300]}
        formatTick={String}
        xTitle="mean altitude, km"
        formatBin={(a, b) => `${a}–${b} km`}
        total={5}
        outside={[["Above 300 km", 2], ["No mean orbit", 0]]}
      />,
    );
    const plot = screen.getByRole("img", { name: /Mean altitude: 5 objects in 2 bins/ });
    fireEvent.keyDown(plot, { key: "ArrowRight" });
    const tooltip = screen.getByRole("status");
    expect(tooltip).toHaveTextContent("3 objects");
    expect(tooltip).toHaveTextContent("100–200 km");
    expect(tooltip).toHaveTextContent("60.0% of 5");
    fireEvent.click(screen.getByRole("button", { name: "Table" }));
    const rows = within(screen.getByRole("table")).getAllByRole("row");
    expect(rows.map((r) => r.textContent)).toEqual([
      "mean altitude, kmObjectsShare",
      "100–200 km360.0%",
      "200–300 km00.0%",
      "Above 300 km240.0%",
    ]);
  });
});
