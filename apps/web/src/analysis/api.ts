/** SGP4 analysis of a catalog satellite: its API calls and TanStack Query hooks. */
"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { apiUrl } from "@/charts/figure";
import { createApiClient } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";

export type StateResponse = components["schemas"]["StateResponse"];
export type TrackResponse = components["schemas"]["TrackResponse"];
export type PassesResponse = components["schemas"]["PassesResponse"];
export type GroundPoint = components["schemas"]["GroundPoint"];
export type PassOut = components["schemas"]["PassOut"];
export type EphemerisResponse = components["schemas"]["EphemerisResponse"];
export type DriftResponse = components["schemas"]["DriftResponse"];
export type LambertResponse = components["schemas"]["LambertResponse"];
export type LambertPoint = components["schemas"]["LambertPoint"];

/** What a transfer sweep asks for (minutes; null: the API's defaults). */
export interface TransferAsk {
  to: number;
  /** Fixed when asked, "now" included: each Compute is its own question. */
  departIso: string;
  tofMinMin: number | null;
  tofMaxMin: number | null;
}
export type ElementSet = components["schemas"]["ElementSet"];

/** The longest ephemeris the API serves (hours). */
export const MAX_EPHEMERIS_HOURS = 240;

export interface Station {
  lat: number;
  lon: number;
  heightM: number;
}

export class AnalysisError extends Error {
  constructor(
    message: string,
    readonly status?: number,
  ) {
    super(message);
  }
}

function message(error: unknown, fallback: string): string {
  const detail = (error as { detail?: unknown } | undefined)?.detail;
  if (Array.isArray(detail) && typeof detail[0]?.msg === "string") return detail[0].msg;
  return fallback;
}

/** Where the satellite is now, refreshed every 10 s. */
export function useSatelliteState(norad: number) {
  return useQuery({
    queryKey: ["analysis", "state", norad],
    refetchInterval: 10_000,
    retry: false,
    queryFn: async () => {
      const { data, error, response } = await createApiClient().GET("/v1/analysis/satellites/{norad_id}/state", {
        params: { path: { norad_id: norad } },
      });
      if (!data) throw new AnalysisError(message(error, "The position could not be computed."), response.status);
      return data;
    },
  });
}

/** Δv to reach another satellite over a range of flight times (Lambert), once asked. */
export function useTransfer(norad: number, ask: TransferAsk | null) {
  return useQuery({
    queryKey: ["analysis", "transfer", norad, ask],
    enabled: ask !== null,
    retry: false,
    placeholderData: keepPreviousData,
    queryFn: async () => {
      const { data, error } = await createApiClient().GET("/v1/analysis/satellites/{norad_id}/transfer", {
        params: {
          path: { norad_id: norad },
          query: {
            to: ask!.to,
            depart: ask!.departIso,
            tof_min_s: ask!.tofMinMin !== null ? ask!.tofMinMin * 60 : undefined,
            tof_max_s: ask!.tofMaxMin !== null ? ask!.tofMaxMin * 60 : undefined,
          },
        },
      });
      if (!data) throw new AnalysisError(message(error, "The transfer could not be computed."));
      return data;
    },
  });
}

/** How the orbit's plane and perigee turn under J2 (fixed for an element set). */
export function useDrift(norad: number, enabled: boolean) {
  return useQuery({
    queryKey: ["analysis", "drift", norad],
    enabled,
    retry: false,
    queryFn: async () => {
      const { data, error } = await createApiClient().GET("/v1/analysis/satellites/{norad_id}/drift", {
        params: { path: { norad_id: norad } },
      });
      if (!data) throw new AnalysisError(message(error, "The drift could not be computed."));
      return data;
    },
  });
}

/** The ground track from `startIso` for `minutes`. */
export function useTrack(norad: number, startIso: string | null, minutes: number, stepS: number) {
  return useQuery({
    queryKey: ["analysis", "track", norad, startIso, minutes, stepS],
    enabled: startIso !== null,
    placeholderData: keepPreviousData,
    queryFn: async () => {
      const { data, error } = await createApiClient().GET("/v1/analysis/satellites/{norad_id}/track", {
        params: { path: { norad_id: norad }, query: { start: startIso!, minutes, step_s: stepS } },
      });
      if (!data) throw new AnalysisError(message(error, "The ground track could not be computed."));
      return data;
    },
  });
}

export function usePasses(norad: number, station: Station | null, days: number, minElevation: number) {
  return useQuery({
    queryKey: ["analysis", "passes", norad, station, days, minElevation],
    enabled: station !== null,
    placeholderData: keepPreviousData,
    queryFn: async () => {
      const { data, error } = await createApiClient().GET("/v1/analysis/satellites/{norad_id}/passes", {
        params: {
          path: { norad_id: norad },
          query: { lat: station!.lat, lon: station!.lon, height_m: station!.heightM, days, min_elevation: minElevation },
        },
      });
      if (!data) throw new AnalysisError(message(error, "The passes could not be computed."));
      return data;
    },
  });
}

/**
 * SGP4 states for the 3D view, from ``startMs`` for ``hours`` plus half an
 * orbit either side (so the orbit around any instant can be drawn).
 */
export async function fetchEphemeris(norad: number, startMs: number, hours: number): Promise<EphemerisResponse> {
  const { data, error, response } = await createApiClient().GET("/v1/analysis/satellites/{norad_id}/ephemeris", {
    params: {
      path: { norad_id: norad },
      query: { start: new Date(startMs).toISOString(), hours: Math.min(hours, MAX_EPHEMERIS_HOURS), pad: true },
    },
  });
  if (!data) throw new AnalysisError(message(error, "The satellite's positions could not be computed."), response.status);
  return data;
}

const COMPASS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"];

/** "144° SE" */
export function formatAzimuth(deg: number | null | undefined): string {
  if (deg === null || deg === undefined) return "–";
  const point = COMPASS[Math.round(((deg % 360) + 360) % 360 / 22.5) % 16];
  return `${Math.round(deg)}° ${point}`;
}

/** "51.48° N", "0.00° W" */
export function formatLatLon(value: number, axis: "lat" | "lon"): string {
  const hemisphere = axis === "lat" ? (value >= 0 ? "N" : "S") : value >= 0 ? "E" : "W";
  return `${Math.abs(value).toFixed(2)}° ${hemisphere}`;
}

/** "6 min 43 s" */
export function formatSeconds(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "–";
  const m = Math.floor(seconds / 60);
  const s = Math.round(seconds - m * 60);
  return m > 0 ? `${m} min ${s} s` : `${s} s`;
}

/** Split a ground track where it crosses the antimeridian, so lines never span the map. */
export function splitAtAntimeridian<T extends { lon_deg: number }>(points: T[]): T[][] {
  const runs: T[][] = [];
  let run: T[] = [];
  for (const p of points) {
    const last = run[run.length - 1];
    if (last && Math.abs(p.lon_deg - last.lon_deg) > 180) {
      runs.push(run);
      run = [];
    }
    run.push(p);
  }
  if (run.length) runs.push(run);
  return runs;
}

// ---------------------------------------------------------------- figures (docs/adr/0012)

const satellite = (norad: number) => `/v1/analysis/satellites/${norad}`;

/** The ground track (a map) or its height over time, for the same window the page shows. */
export function trackFigure(
  norad: number,
  startIso: string,
  minutes: number,
  stepS: number,
  chart: "map" | "height",
  nowIso?: string,
  station?: Station | null,
): string {
  return apiUrl(`${satellite(norad)}/track/figure`, {
    chart,
    start: startIso,
    minutes,
    step_s: stepS,
    now: nowIso,
    station_lat: chart === "map" ? station?.lat : undefined,
    station_lon: chart === "map" ? station?.lon : undefined,
  });
}

/** The passes the page lists: the same station, window and start (as the API reported it). */
export function passesFigure(norad: number, data: PassesResponse): string {
  return apiUrl(`${satellite(norad)}/passes/figure`, {
    lat: data.station.lat_deg,
    lon: data.station.lon_deg,
    height_m: data.station.height_m,
    min_elevation: data.min_elevation_deg,
    days: data.days,
    start: data.start,
  });
}

export function driftFigure(norad: number): string {
  return apiUrl(`${satellite(norad)}/drift/figure`);
}

/** The sweep the page shows: the same target, departure and flight times. */
export function transferFigure(norad: number, ask: TransferAsk): string {
  return apiUrl(`${satellite(norad)}/transfer/figure`, {
    to: ask.to,
    depart: ask.departIso,
    tof_min_s: ask.tofMinMin !== null ? ask.tofMinMin * 60 : undefined,
    tof_max_s: ask.tofMaxMin !== null ? ask.tofMaxMin * 60 : undefined,
  });
}
