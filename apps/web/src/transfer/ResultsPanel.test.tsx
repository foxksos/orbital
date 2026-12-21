import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { createClock } from "@/sim/clock";
import { SimulationProvider } from "@/sim/context";
import type { CompareResponse, PropellantResponse } from "./data";
import { formatKg, ResultsPanel } from "./ResultsPanel";

const MODEL = {
  dynamics: "two-body, impulsive burns",
  frame: "ECI",
  central_body: { name: "Earth" as const, mu_m3s2: 3.986004418e14, radius_m: 6_378_137 },
  assumptions: [],
  notices: [],
};

function burn(role: "departure" | "arrival", timeS: number, dv: number) {
  return {
    role,
    time_s: timeS,
    argument_of_latitude_deg: 0,
    radius_m: 0,
    delta_v_ms: dv,
    plane_change_deg: 0,
    position_m: [1, 0, 0] as [number, number, number],
    delta_v_vector_ms: [0, dv, 0] as [number, number, number],
  };
}

const COMPARE: CompareResponse = {
  outcomes: [
    {
      key: "hohmann",
      kind: "hohmann",
      result: {
        strategy: "hohmann",
        plane_change_strategy: null,
        intermediate_radius_m: null,
        delta_v_total_ms: 3892.554,
        time_of_flight_s: 18_923,
        burns: [burn("departure", 0, 2425.73), burn("arrival", 18_923, 1466.824)],
        coasts: [],
      },
      notices: [],
    },
  ],
  lowest_delta_v_key: "hohmann",
  shortest_time_key: "hohmann",
  reference_orbits: null,
  model: MODEL,
};

const PROPELLANT: PropellantResponse = {
  result: {
    burns: [
      { delta_v_ms: 2425.73, mass_before_kg: 3457.02, propellant_kg: 1861.15, mass_after_kg: 1595.87 },
      { delta_v_ms: 1466.824, mass_before_kg: 1595.87, propellant_kg: 595.87, mass_after_kg: 1000 },
    ],
    start_mass_kg: 3457.02,
    final_mass_kg: 1000,
    propellant_kg: 2457.02,
    propellant_fraction: 0.7107,
    mass_ratio: 3.457,
    exhaust_velocity_ms: 3138.128,
  },
  model: {
    ...MODEL,
    notices: [{ code: "beyond_one_stage", severity: "warning" as const, message: "More than one stage carries." }],
  },
};

describe("propellant in the results", () => {
  it("shows each burn's propellant and the whole budget", () => {
    render(
      <SimulationProvider clock={createClock(Date.UTC(2026, 11, 21))}>
        <ResultsPanel
          data={COMPARE}
          selected="hohmann"
          onSelect={() => {}}
          error={null}
          propellant={PROPELLANT}
          massIs="final"
        />
      </SimulationProvider>,
    );
    const selected = screen.getByTestId("selected-strategy");
    expect(within(selected).getByText("1,861 kg of propellant")).toBeInTheDocument();
    expect(within(selected).getByText("596 kg of propellant")).toBeInTheDocument();
    expect(screen.getByTestId("propellant-total")).toHaveTextContent(
      "Propellant 2,457 kg (71% of 3,457 kg at the start, 1,000 kg delivered), at an exhaust velocity of 3,138 m/s.",
    );
    expect(within(selected).getByText("More than one stage carries.")).toBeInTheDocument();
  });

  it("says why there is no propellant when the spacecraft fields cannot", () => {
    render(
      <SimulationProvider clock={createClock(Date.UTC(2026, 11, 21))}>
        <ResultsPanel
          data={COMPARE}
          selected="hohmann"
          onSelect={() => {}}
          error={null}
          propellantProblem="The propellant could not be computed: The API answered HTTP 500."
          massIs="final"
        />
      </SimulationProvider>,
    );
    expect(screen.getByRole("alert")).toHaveTextContent("The API answered HTTP 500.");
    expect(screen.queryByTestId("propellant-total")).toBeNull();
    expect(screen.queryByText(/of propellant/)).toBeNull();
  });

  it("formats whole kilograms", () => {
    expect(formatKg(1861.15)).toBe("1,861 kg");
    expect(formatKg(0.4)).toBe("0 kg");
  });
});
