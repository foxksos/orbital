"use client";

import { useQuery } from "@tanstack/react-query";
import type { OrbitElements } from "@/physics/kepler";
import { createApiClient } from "./client";
import type { components } from "./schema";

export type OrbitPropertiesResponse = components["schemas"]["OrbitPropertiesResponse"];

/** One orbit as ECI positions from the backend (the drawing's source of truth). */
export function useOrbitSample(elements: OrbitElements) {
  return useQuery({
    queryKey: ["orbit-sample", elements],
    staleTime: Infinity,
    queryFn: async () => {
      const { data, error } = await createApiClient().POST("/v1/orbits/sample", {
        body: { elements, max_turn_deg: 1.5 },
      });
      if (!data) throw new Error(error ? JSON.stringify(error) : "orbit sample failed");
      return data;
    },
  });
}

/** Period, apsides and notices for an orbit, from the backend. */
export function useOrbitProperties(elements: OrbitElements | null) {
  return useQuery({
    queryKey: ["orbit-properties", elements],
    enabled: elements !== null,
    staleTime: Infinity,
    queryFn: async () => {
      const { data, error } = await createApiClient().POST("/v1/orbits/properties", {
        body: { elements: elements! },
      });
      if (!data) throw new Error(error ? JSON.stringify(error) : "orbit properties failed");
      return data;
    },
  });
}
