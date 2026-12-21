import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { color } from "@/styles/tokens";
import { ChartFrame } from "./ChartFrame";
import { apiUrl, figureHref } from "./figure";
import { LineChart } from "./LineChart";
import { indexPoints, nearestPoint, ScatterChart } from "./ScatterChart";
import { formatUtcTick, utcTicks } from "./scales";

beforeEach(() => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  // jsdom has no canvas: the scatter draws nothing and still answers the pointer.
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("figure links", () => {
  it("build the API's URLs, leaving empty parameters out", () => {
    expect(apiUrl("/v1/data/scatter/figure", { group: "active", q: "", scope: "low", regime: undefined })).toBe(
      "/api/v1/data/scatter/figure?group=active&scope=low",
    );
    expect(apiUrl("/v1/analysis/satellites/25544/drift/figure")).toBe("/api/v1/analysis/satellites/25544/drift/figure");
    expect(figureHref("/api/v1/x/figure?chart=map&format=png", "svg")).toBe("/api/v1/x/figure?chart=map&format=svg");
    expect(figureHref("/api/v1/x/figure", "png")).toBe("/api/v1/x/figure?format=png");
  });

  it("offer the chart as SVG and PNG downloads", () => {
    render(
      <ChartFrame title="Inclination" table={<table />} figure="/api/v1/data/statistics/figure?chart=inclination">
        <svg />
      </ChartFrame>,
    );
    const links = within(screen.getByRole("group", { name: "Inclination as a figure" })).getAllByRole("link");
    expect(links.map((a) => [a.textContent, a.getAttribute("href"), a.hasAttribute("download")])).toEqual([
      ["SVG", "/api/v1/data/statistics/figure?chart=inclination&format=svg", true],
      ["PNG", "/api/v1/data/statistics/figure?chart=inclination&format=png", true],
    ]);
  });
});

describe("UTC time ticks", () => {
  it("fall on round times and write the date at midnight", () => {
    const start = Date.parse("2026-12-20T18:00:00Z");
    const { ticks, stepMs } = utcTicks(start, start + 4.6 * 3_600_000);
    expect(stepMs).toBe(3_600_000);
    expect(ticks.map((t) => formatUtcTick(t, stepMs))).toEqual(["18:00", "19:00", "20:00", "21:00", "22:00"]);
    const days = utcTicks(start, start + 2 * 86_400_000);
    expect(days.ticks.map((t) => formatUtcTick(t, days.stepMs))).toEqual(["21 Dec", "12:00", "22 Dec", "12:00"]);
  });
});

describe("LineChart", () => {
  const xs = [0, 30, 60, 90];
  const chart = (
    <LineChart
      title="Rates"
      xs={xs}
      series={[
        { key: "node", label: "node", color: color.series1, ys: [-8, -5, 0, 1] },
        { key: "perigee", label: "perigee", color: color.series2, ys: [16, 9, -2, -4] },
      ]}
      xDomain={[0, 90]}
      yDomain={[-10, 20]}
      xTicks={[0, 90]}
      yTicks={[-10, 0, 10, 20]}
      formatX={(v) => `${v}°`}
      formatY={String}
      xTitle="inclination, °"
      yTitle="°/day"
      references={[{ axis: "y", value: 0.9856, label: "sun-synchronous" }]}
      marks={[{ x: 30, y: -5, color: color.series1 }]}
      endLabels
      readout={(k) => <strong>{`node ${[-8, -5, 0, 1][k]}`}</strong>}
      describe="Rates against inclination"
      table={<table aria-label="rates table" />}
    />
  );

  it("names its lines at their ends and its reference line", () => {
    render(chart);
    const plot = screen.getByRole("img", { name: /Rates against inclination/ });
    expect(within(plot).getByText("node")).toBeInTheDocument();
    expect(within(plot).getByText("perigee")).toBeInTheDocument();
    expect(within(plot).getByText("sun-synchronous")).toBeInTheDocument();
  });

  it("reads values with the arrow keys", () => {
    render(chart);
    const plot = screen.getByRole("img", { name: /Rates against inclination/ });
    fireEvent.keyDown(plot, { key: "ArrowRight" });
    fireEvent.keyDown(plot, { key: "ArrowRight" });
    expect(screen.getByRole("status")).toHaveTextContent("node -5");
    fireEvent.keyDown(plot, { key: "ArrowLeft" });
    expect(screen.getByRole("status")).toHaveTextContent("node -8");
    fireEvent.click(screen.getByRole("button", { name: "Table" }));
    expect(screen.getByRole("table", { name: "rates table" })).toBeInTheDocument();
  });

  it("draws stems from a threshold", () => {
    const { container } = render(
      <LineChart
        title="Passes"
        xs={[1, 2]}
        series={[{ key: "p", label: "passes", color: color.series1, ys: [40, 80] }]}
        mode="stems"
        stemFrom={10}
        xDomain={[0, 3]}
        yDomain={[0, 90]}
        xTicks={[]}
        yTicks={[0, 90]}
        formatX={String}
        formatY={String}
        xTitle="UTC"
        yTitle="°"
        readout={() => null}
        describe="Passes"
        table={<table />}
      />,
    );
    expect(container.querySelectorAll("circle")).toHaveLength(2);
    expect(container.querySelectorAll("path")).toHaveLength(0);
  });
});

describe("ScatterChart", () => {
  it("finds the nearest dot within reach, not beyond", () => {
    const index = indexPoints([10, 30, NaN], [10, 10, 5], 12);
    expect(nearestPoint(index, 12, 11)).toBe(0);
    expect(nearestPoint(index, 26, 12)).toBe(1);
    expect(nearestPoint(index, 60, 60)).toBeNull();
    expect(nearestPoint(index, 0, 5)).toBe(0); // the NaN dot is not on the plot
  });

  it("reads the dot under the pointer and lists the crowded cells as a table", () => {
    render(
      <ScatterChart
        title="Inclination and mean altitude"
        xs={[0, 90]}
        ys={[100, 2_000]}
        xDomain={[0, 180]}
        yDomain={[100, 2_000]}
        xTicks={[0, 180]}
        yTicks={[100, 2_000]}
        formatX={String}
        formatY={String}
        xTitle="inclination"
        yTitle="km"
        outline={{ x0: 0, x1: 2, y0: 100, y1: 125 }}
        readout={(k) => <strong>{["ONE", "TWO"][k]}</strong>}
        describe="2 objects"
        table={<table aria-label="crowded" />}
      />,
    );
    const surface = screen.getByRole("img", { name: "2 objects" });
    vi.spyOn(surface, "getBoundingClientRect").mockReturnValue({ left: 0, top: 0 } as DOMRect);
    // The first dot sits at the plot's lower-left corner (60, 268) in a 480 x 300 chart.
    fireEvent.mouseMove(surface, { clientX: 63, clientY: 266 });
    expect(screen.getByRole("status")).toHaveTextContent("ONE");
    fireEvent.mouseMove(surface, { clientX: 250, clientY: 150 });
    expect(screen.queryByRole("status")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Table" }));
    expect(screen.getByRole("table", { name: "crowded" })).toBeInTheDocument();
  });
});
