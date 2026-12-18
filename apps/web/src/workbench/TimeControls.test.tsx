import { fireEvent, render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { createClock } from "@/sim/clock";
import { SimulationProvider } from "@/sim/context";
import { TimeControls } from "./TimeControls";

function setup() {
  const clock = createClock(Date.UTC(2026, 11, 18));
  const view = render(
    <SimulationProvider clock={clock}>
      <TimeControls />
      <svg>
        <g role="button" tabIndex={0} data-testid="chart-point" />
      </svg>
      <div data-testid="plain" tabIndex={0} />
    </SimulationProvider>,
  );
  return { clock, view };
}

describe("TimeControls keyboard", () => {
  it("toggles playback with Space on the page", () => {
    const { clock, view } = setup();
    expect(clock.getState().playing).toBe(true);
    fireEvent.keyDown(view.getByTestId("plain"), { code: "Space", key: " " });
    expect(clock.getState().playing).toBe(false);
  });

  it("leaves Space to a focused control, including SVG chart points", () => {
    const { clock, view } = setup();
    fireEvent.keyDown(view.getByTestId("chart-point"), { code: "Space", key: " " });
    fireEvent.keyDown(view.getByRole("button", { name: "Now" }), { code: "Space", key: " " });
    fireEvent.keyDown(view.getByLabelText("Elapsed simulation time"), { code: "Space", key: " " });
    expect(clock.getState().playing).toBe(true);
  });
});
