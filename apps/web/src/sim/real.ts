/**
 * Real satellites in the 3D view: which catalog satellites are shown, and
 * their SGP4 ephemerides for the clock's window (from the API, interpolated
 * in the browser: physics/teme.ts).
 *
 * The set is kept in the URL (``?sats=25544,48274``), so a view can be
 * reloaded or linked to, as ``?epoch=`` already does for the clock.
 */
import { useQueries } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { create } from "zustand";
import { type ElementSet, fetchEphemeris } from "@/analysis/api";
import { formatAge } from "@/data/format";
import { type Ephemeris, makeEphemeris, parseUtcMs } from "@/physics/teme";
import { type ClockState } from "./clock";
import { useClock, useSimulation } from "./context";
import { useView } from "./view";

/** At most this many at once: each is a labeled marker and an orbit. */
export const MAX_REAL_SATELLITES = 12;

/** The view's id for a real satellite (preset satellites have ids like "iss-1"). */
export const realId = (norad: number): string => `sat-${norad}`;

export function noradOf(id: string | null | undefined): number | null {
  const match = id ? /^sat-(\d+)$/.exec(id) : null;
  return match ? Number(match[1]) : null;
}

const isNorad = (n: number) => Number.isInteger(n) && n >= 1 && n <= 999_999_999;

/** NORAD numbers from ``?sats=…``: valid, distinct, at most MAX_REAL_SATELLITES. */
export function parseSats(search: string): number[] {
  const raw = new URLSearchParams(search).get("sats");
  const out: number[] = [];
  for (const part of raw?.split(",") ?? []) {
    const n = Number(part.trim());
    if (part.trim() && isNorad(n) && !out.includes(n)) out.push(n);
    if (out.length === MAX_REAL_SATELLITES) break;
  }
  return out;
}

/** ``search`` with ``sats`` set to these numbers (or removed), other parameters kept. */
export function withSats(search: string, norads: readonly number[]): string {
  const params = new URLSearchParams(search);
  if (norads.length) params.set("sats", norads.join(","));
  else params.delete("sats");
  const query = params.toString().replaceAll("%2C", ",");
  return query ? `?${query}` : "";
}

interface RealSatellitesState {
  norads: number[];
  /** False if it is already shown or the set is full. */
  add(norad: number): boolean;
  remove(norad: number): void;
  replace(norads: readonly number[]): void;
}

export const useRealSatellites = create<RealSatellitesState>()((set, get) => ({
  norads: [],
  add: (norad) => {
    const { norads } = get();
    if (!isNorad(norad) || norads.includes(norad) || norads.length >= MAX_REAL_SATELLITES) return false;
    set({ norads: [...norads, norad] });
    return true;
  },
  remove: (norad) => set({ norads: get().norads.filter((n) => n !== norad) }),
  replace: (norads) => set({ norads: [...new Set(norads.filter(isNorad))].slice(0, MAX_REAL_SATELLITES) }),
}));

/**
 * Show the set ``?sats=`` names, after a navigation that keeps the workbench
 * mounted (the header's link to "/", say): a selection the set no longer
 * holds is cleared. Nothing changes when the URL already matches.
 */
export function followSatsInUrl(search: string): void {
  const wanted = parseSats(search);
  const { norads, replace } = useRealSatellites.getState();
  if (wanted.length === norads.length && wanted.every((n, k) => n === norads[k])) return;
  replace(wanted);
  const view = useView.getState();
  const selected = noradOf(view.selectedSatelliteId);
  if (selected !== null && !wanted.includes(selected)) view.select(null);
}

export interface RealSatellite {
  norad: number;
  elementSet: ElementSet;
  /** The element set's epoch, Unix ms. */
  epochMs: number;
  ephemeris: Ephemeris;
  /** One revolution, seconds (the catalog's period, else the ephemeris' span). */
  periodS: number;
  interpolationErrorM: number;
  accuracy: string;
}

export async function loadRealSatellite(norad: number, startMs: number, windowS: number): Promise<RealSatellite> {
  const data = await fetchEphemeris(norad, startMs, windowS / 3_600);
  const ephemeris = makeEphemeris(data);
  const span = ephemeris.t.length ? ephemeris.t[ephemeris.t.length - 1]! - ephemeris.t[0]! : 0;
  return {
    norad,
    elementSet: data.element_set,
    epochMs: parseUtcMs(data.element_set.epoch),
    ephemeris,
    periodS: data.element_set.period_min ? data.element_set.period_min * 60 : span,
    interpolationErrorM: data.interpolation_error_m,
    accuracy: data.model.accuracy,
  };
}

export interface RealSatelliteEntry {
  norad: number;
  data: RealSatellite | undefined;
  error: Error | null;
  pending: boolean;
}

/** The shown satellites with their ephemerides for the clock's epoch and window. */
export function useRealSatelliteData(): RealSatelliteEntry[] {
  const norads = useRealSatellites((s) => s.norads);
  const epochMs = useClock((s) => s.epochMs);
  const windowS = useClock((s) => s.windowS);
  return useQueries({
    queries: norads.map((norad) => ({
      queryKey: ["analysis", "ephemeris", norad, epochMs, windowS] as const,
      queryFn: () => loadRealSatellite(norad, epochMs, windowS),
      retry: false,
      // A newer element set may arrive with a catalog download; no need to poll for it.
      staleTime: 30 * 60_000,
      refetchOnWindowFocus: false,
    })),
    combine: (results) =>
      results.map((result, k) => ({
        norad: norads[k]!,
        data: result.data,
        error: result.error,
        pending: result.isPending,
      })),
  });
}

/** Under a minute either way, an element set's age reads as none (not "in 0.0 h"). */
export function settledAge(days: number): number {
  return Math.abs(days) < 1 / 1_440 ? 0 : days;
}

/** "1.2 days old", or "epoch in 3.0 h" for an element set published ahead of its epoch. */
export function elementAgeText(days: number): string {
  const age = settledAge(days);
  return age >= 0 ? `${formatAge(age)} old` : `epoch ${formatAge(age)}`;
}

export const simTimeMs = (clock: Pick<ClockState, "epochMs" | "elapsedS">): number =>
  clock.epochMs + clock.elapsedS * 1_000;

/** The simulated time, re-read every ``everyMs`` (for text that need not follow every frame). */
export function useSimTimeMs(everyMs: number): number {
  const { clock } = useSimulation();
  const [now, setNow] = useState(() => simTimeMs(clock.getState()));
  useEffect(() => {
    const timer = window.setInterval(() => setNow(simTimeMs(clock.getState())), everyMs);
    return () => window.clearInterval(timer);
  }, [clock, everyMs]);
  return now;
}
