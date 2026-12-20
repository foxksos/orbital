"use client";

import { createContext, type ReactNode, useContext, useMemo } from "react";
import { useStore } from "zustand";
import type { ClockState, ClockStore } from "./clock";
import { type Preset, presetsAt } from "./presets";

interface Simulation {
  clock: ClockStore;
  presets: Preset[];
}

const SimulationContext = createContext<Simulation | null>(null);

export function SimulationProvider({ clock, children }: { clock: ClockStore; children: ReactNode }) {
  const epochMs = useStore(clock, (s) => s.epochMs);
  const presets = useMemo(() => presetsAt(epochMs), [epochMs]);
  const value = useMemo(() => ({ clock, presets }), [clock, presets]);
  return <SimulationContext.Provider value={value}>{children}</SimulationContext.Provider>;
}

export function useSimulation(): Simulation {
  const simulation = useContext(SimulationContext);
  if (!simulation) throw new Error("useSimulation needs a SimulationProvider");
  return simulation;
}

/** Subscribe to part of the clock (re-renders when the selected value changes). */
export function useClock<T>(selector: (state: ClockState) => T): T {
  return useStore(useSimulation().clock, selector);
}
