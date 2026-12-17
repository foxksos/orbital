import createClient from "openapi-fetch";
import type { components, paths } from "./schema";

export type Health = components["schemas"]["HealthResponse"];

/**
 * Typed client for the ORBITAL API, reached through the same-origin `/api`
 * proxy. Types come from services/api/openapi.json (`pnpm --filter web gen:api`).
 */
export function createApiClient(origin: string = globalThis.location?.origin ?? "") {
  return createClient<paths>({
    baseUrl: `${origin}/api`,
    // Resolve fetch per call, so tests can stub it after the client exists.
    fetch: (request) => globalThis.fetch(request),
  });
}
