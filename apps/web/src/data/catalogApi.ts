/** The satellite catalog's API calls and their TanStack Query hooks. */
"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiUrl } from "@/charts/figure";
import { createApiClient } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";

export type GroupStatus = components["schemas"]["GroupStatus"];
export type SnapshotInfo = components["schemas"]["SnapshotInfo"];
export type Satellite = components["schemas"]["Satellite"];
export type SatellitesResponse = components["schemas"]["SatellitesResponse"];
export type StatisticsResponse = components["schemas"]["StatisticsResponse"];
export type HistogramOut = components["schemas"]["HistogramOut"];
export type ScatterResponse = components["schemas"]["ScatterResponse"];
export type Cell = components["schemas"]["Cell"];

export type SortKey = "name" | "norad_id" | "regime" | "perigee" | "apogee" | "inclination" | "period" | "eccentricity" | "epoch";
export type Regime = "" | "LEO" | "MEO" | "GEO" | "HEO" | "Other" | "Unknown";
export const REGIMES: Exclude<Regime, "">[] = ["LEO", "MEO", "GEO", "HEO", "Other", "Unknown"];

/** What the table shows: inputs as typed (numbers are parsed when sent). */
export interface CatalogFilters {
  regime: Regime;
  inclinationMin: string;
  inclinationMax: string;
  altitudeMin: string;
  altitudeMax: string;
  maxAgeDays: string;
  q: string;
}

export const NO_FILTERS: CatalogFilters = {
  regime: "",
  inclinationMin: "",
  inclinationMax: "",
  altitudeMin: "",
  altitudeMax: "",
  maxAgeDays: "",
  q: "",
};

export interface CatalogView {
  group: string;
  filters: CatalogFilters;
  sort: SortKey;
  order: "asc" | "desc";
}

export class CatalogError extends Error {}

function message(error: unknown, fallback: string): string {
  const detail = (error as { detail?: unknown } | undefined)?.detail;
  if (Array.isArray(detail) && typeof detail[0]?.msg === "string") return detail[0].msg;
  return fallback;
}

function number(text: string): number | undefined {
  const value = Number(text.trim());
  return text.trim() !== "" && Number.isFinite(value) ? value : undefined;
}

/** The query parameters of a view (shared by the table and the CSV export). */
export function queryOf(view: CatalogView) {
  const f = view.filters;
  return {
    group: view.group,
    regime: f.regime || undefined,
    inclination_min: number(f.inclinationMin),
    inclination_max: number(f.inclinationMax),
    altitude_min_km: number(f.altitudeMin),
    altitude_max_km: number(f.altitudeMax),
    max_age_days: number(f.maxAgeDays) && number(f.maxAgeDays)! > 0 ? number(f.maxAgeDays) : undefined,
    q: f.q.trim() || undefined,
    sort: view.sort,
    order: view.order,
  };
}

export function exportHref(view: CatalogView): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(queryOf(view))) if (value !== undefined) params.set(key, String(value));
  return `/api/v1/data/satellites.csv?${params.toString()}`;
}

/** The filters of a view as figure parameters (a figure has no order or page). */
function figureQuery(view: CatalogView) {
  return { ...queryOf(view), sort: undefined, order: undefined };
}

/** The report of the same view, from the snapshot the page is showing. */
export function reportSpec(view: CatalogView, snapshot: number): components["schemas"]["PopulationSpec"] {
  const query = queryOf(view);
  return {
    kind: "population",
    group: query.group,
    snapshot,
    regime: query.regime,
    inclination_min: query.inclination_min,
    inclination_max: query.inclination_max,
    altitude_min_km: query.altitude_min_km,
    altitude_max_km: query.altitude_max_km,
    max_age_days: query.max_age_days,
    q: query.q,
  };
}

/** A population chart's figure (docs/adr/0012), for the same view the table shows. */
export function statisticsFigure(view: CatalogView, chart: "regimes" | "inclination" | "altitude", scope?: "low" | "all"): string {
  return apiUrl("/v1/data/statistics/figure", { ...figureQuery(view), chart, scope });
}

export function scatterFigure(view: CatalogView, scope: "low" | "all"): string {
  return apiUrl("/v1/data/scatter/figure", { ...figureQuery(view), scope });
}

export function useGroups(enabled = true) {
  return useQuery({
    queryKey: ["catalog", "groups"],
    enabled,
    // When the next download is allowed moves on with the clock.
    refetchInterval: 60_000,
    queryFn: async () => {
      const { data } = await createApiClient().GET("/v1/data/groups");
      if (!data) throw new CatalogError("The catalog needs the ORBITAL API, which is unreachable.");
      return data;
    },
  });
}

export function useSatellites(view: CatalogView, pageSize: number, offset: number, enabled: boolean) {
  return useQuery({
    queryKey: ["catalog", "satellites", view, pageSize, offset],
    enabled,
    placeholderData: keepPreviousData,
    queryFn: async () => {
      const { data, error } = await createApiClient().GET("/v1/data/satellites", {
        params: { query: { ...queryOf(view), limit: pageSize, offset } },
      });
      if (!data) throw new CatalogError(message(error, "The catalog could not be read."));
      return data;
    },
  });
}

/** Population statistics of the same view the table shows (its order does not matter). */
export function useStatistics(view: CatalogView, enabled: boolean) {
  const query = queryOf(view);
  return useQuery({
    queryKey: ["catalog", "statistics", view.group, view.filters],
    enabled,
    placeholderData: keepPreviousData,
    queryFn: async () => {
      const { data, error } = await createApiClient().GET("/v1/data/statistics", { params: { query } });
      if (!data) throw new CatalogError(message(error, "The statistics could not be computed."));
      return data;
    },
  });
}

/** Every object's inclination and mean altitude in the same view, and where they crowd. */
export function useScatter(view: CatalogView, enabled: boolean) {
  const query = queryOf(view);
  return useQuery({
    queryKey: ["catalog", "scatter", view.group, view.filters],
    enabled,
    placeholderData: keepPreviousData,
    queryFn: async () => {
      const { data, error } = await createApiClient().GET("/v1/data/scatter", { params: { query } });
      if (!data) throw new CatalogError(message(error, "The scatter could not be computed."));
      return data;
    },
  });
}

function useInvalidate() {
  const client = useQueryClient();
  return () => {
    void client.invalidateQueries({ queryKey: ["catalog"] });
    void client.invalidateQueries({ queryKey: ["fetches"] });
    void client.invalidateQueries({ queryKey: ["sources"] });
  };
}

export function useRefresh() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: async (group: string) => {
      const { data, error } = await createApiClient().POST("/v1/data/groups/{group}/refresh", {
        params: { path: { group } },
      });
      if (!data) throw new CatalogError(message(error, "The download failed."));
      return data;
    },
    // A refusal is logged too: refresh the log and the rules' state either way.
    onSettled: invalidate,
  });
}

export function useTracking() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: async ({ group, tracked }: { group: string; tracked: boolean }) => {
      const { data, error } = await createApiClient().PUT("/v1/data/groups/{group}/tracking", {
        params: { path: { group } },
        body: { tracked },
      });
      if (!data) throw new CatalogError(message(error, "The change could not be saved."));
      return data;
    },
    onSuccess: invalidate,
  });
}
