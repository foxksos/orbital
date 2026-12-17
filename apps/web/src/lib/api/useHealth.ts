"use client";

import { useQuery } from "@tanstack/react-query";
import { type Health, createApiClient } from "./client";

export type HealthState =
  | { kind: "checking" }
  | { kind: "online" | "degraded"; health: Health; latencyMs: number }
  | { kind: "offline"; reason: string };

export const HEALTH_REFRESH_MS = 10_000;

async function fetchHealth(): Promise<{ health: Health; latencyMs: number }> {
  const started = performance.now();
  const { data, error, response } = await createApiClient().GET("/health");
  const latencyMs = performance.now() - started;
  if (data) return { health: data, latencyMs };
  // 503 still carries a HealthResponse: the API runs, its core does not.
  if (response.status === 503 && error) return { health: error, latencyMs };
  throw new Error(`The API answered HTTP ${response.status}.`);
}

/** Live API health, refreshed every 10 s. */
export function useHealth(): HealthState {
  const query = useQuery({
    queryKey: ["health"],
    queryFn: fetchHealth,
    refetchInterval: HEALTH_REFRESH_MS,
    retry: false,
  });
  if (query.isPending) return { kind: "checking" };
  if (query.isError) return { kind: "offline", reason: query.error.message };
  const { health, latencyMs } = query.data;
  return { kind: health.status === "ok" ? "online" : "degraded", health, latencyMs };
}
