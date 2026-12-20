/** The library's API calls and their TanStack Query hooks. */
"use client";

import { keepPreviousData, useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createApiClient } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";

export type PaperSummary = components["schemas"]["PaperSummary"];
export type PaperDetail = components["schemas"]["PaperDetail"];
export type PaperUpdate = components["schemas"]["PaperUpdate"];
export type LibraryStats = components["schemas"]["LibraryStats"];
export type ImportResponse = components["schemas"]["ImportResponse"];
export type ArxivCandidate = components["schemas"]["ArxivCandidate"];
export type NtrsCandidate = components["schemas"]["NtrsCandidate"];
export type Segment = components["schemas"]["Segment"];

export interface SearchParams {
  q: string;
  source: "local" | "arxiv" | "ntrs" | "";
  tag: string;
  author: string;
  yearFrom: string;
  yearTo: string;
}

export const EMPTY_SEARCH: SearchParams = { q: "", source: "", tag: "", author: "", yearFrom: "", yearTo: "" };

/** The API's message from `{"detail": [{"msg"}]}`, or a fallback. */
export function problemMessage(error: unknown, fallback: string): string {
  const detail = (error as { detail?: unknown } | undefined)?.detail;
  if (Array.isArray(detail) && typeof detail[0]?.msg === "string") return detail[0].msg;
  if (typeof detail === "string") return detail;
  return fallback;
}

export class LibraryError extends Error {}

function queryOf(p: SearchParams) {
  const year = (v: string) => (/^\d{4}$/.test(v) ? Number(v) : undefined);
  return {
    q: p.q || undefined,
    source: p.source || undefined,
    tag: p.tag || undefined,
    author: p.author || undefined,
    year_from: year(p.yearFrom),
    year_to: year(p.yearTo),
  };
}

/** Query string for the BibTeX export of the papers matching a search. */
export function exportHref(p: SearchParams): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(queryOf(p))) if (value !== undefined) params.set(key, String(value));
  const query = params.toString();
  return `/api/v1/library/export.bib${query ? `?${query}` : ""}`;
}

/** Results a page at a time (the API serves at most 100 per request). */
export function useLibrarySearch(params: SearchParams, pageSize: number) {
  return useInfiniteQuery({
    queryKey: ["library", "search", params, pageSize],
    placeholderData: keepPreviousData,
    initialPageParam: 0,
    queryFn: async ({ pageParam }) => {
      const { data, error } = await createApiClient().GET("/v1/library/papers", {
        params: { query: { ...queryOf(params), limit: pageSize, offset: pageParam } },
      });
      if (!data) throw new LibraryError(problemMessage(error, "The search failed."));
      return data;
    },
    getNextPageParam: (last) => (last.offset + last.papers.length < last.total ? last.offset + last.papers.length : undefined),
  });
}

export function useLibraryStats() {
  return useQuery({
    queryKey: ["library", "stats"],
    queryFn: async () => {
      const { data } = await createApiClient().GET("/v1/library/stats");
      if (!data) throw new LibraryError("The library needs the ORBITAL API, which is unreachable.");
      return data;
    },
  });
}

export function usePaper(id: number | null) {
  return useQuery({
    queryKey: ["library", "paper", id],
    enabled: id !== null,
    queryFn: async () => {
      const { data, error } = await createApiClient().GET("/v1/library/papers/{paper_id}", {
        params: { path: { paper_id: id! } },
      });
      if (!data) throw new LibraryError(problemMessage(error, "This paper could not be loaded."));
      return data;
    },
  });
}

/**
 * Refresh what shows library contents, without making the mutation wait for
 * the refetches (a save is done when the API says so).
 */
function useInvalidate() {
  const client = useQueryClient();
  return () => {
    void client.invalidateQueries({ queryKey: ["library"] });
  };
}

export function useUpdatePaper(id: number) {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: async (body: PaperUpdate) => {
      const { data, error } = await createApiClient().PATCH("/v1/library/papers/{paper_id}", {
        params: { path: { paper_id: id } },
        body,
      });
      if (!data) throw new LibraryError(problemMessage(error, "The change could not be saved."));
      return data;
    },
    onSuccess: invalidate,
  });
}

export function useDeletePaper() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      const { error, response } = await createApiClient().DELETE("/v1/library/papers/{paper_id}", {
        params: { path: { paper_id: id } },
      });
      if (!response.ok) throw new LibraryError(problemMessage(error, "The paper could not be removed."));
    },
    onSuccess: (_data, id) => {
      // The paper is gone: drop its query (a refetch would only 404), refresh the lists.
      client.removeQueries({ queryKey: ["library", "paper", id] });
      void client.invalidateQueries({ queryKey: ["library", "search"] });
      void client.invalidateQueries({ queryKey: ["library", "stats"] });
      void client.invalidateQueries({ queryKey: ["library", "source-search"] });
    },
  });
}

/** POST /v1/library/import/pdf with the file itself as the body. */
export async function uploadPdf(file: File): Promise<ImportResponse> {
  const response = await fetch(`/api/v1/library/import/pdf?filename=${encodeURIComponent(file.name)}`, {
    method: "POST",
    headers: { "content-type": "application/pdf" },
    body: file,
  });
  const body = (await response.json().catch(() => null)) as unknown;
  if (!response.ok) throw new LibraryError(problemMessage(body, `The upload failed (HTTP ${response.status}).`));
  return body as ImportResponse;
}

export function useImport() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: async (
      request: { kind: "arxiv"; id: string; withPdf: boolean } | { kind: "ntrs"; id: string; withPdf: boolean } | { kind: "pdf"; file: File },
    ) => {
      if (request.kind === "pdf") return uploadPdf(request.file);
      const api = createApiClient();
      const { data, error } =
        request.kind === "arxiv"
          ? await api.POST("/v1/library/import/arxiv", { body: { arxiv_id: request.id, with_pdf: request.withPdf } })
          : await api.POST("/v1/library/import/ntrs", { body: { ntrs_id: request.id, with_pdf: request.withPdf } });
      if (!data) throw new LibraryError(problemMessage(error, "The import failed."));
      return data;
    },
    onSuccess: invalidate,
  });
}

export function useSourceSearch(kind: "arxiv" | "ntrs", q: string) {
  return useQuery({
    queryKey: ["library", "source-search", kind, q],
    enabled: q.trim().length > 0,
    retry: false,
    staleTime: 5 * 60_000,
    queryFn: async () => {
      const api = createApiClient();
      const { data, error } =
        kind === "arxiv"
          ? await api.GET("/v1/library/arxiv/search", { params: { query: { q, max_results: 20 } } })
          : await api.GET("/v1/library/ntrs/search", { params: { query: { q, size: 20 } } });
      if (!data) throw new LibraryError(problemMessage(error, `The ${kind === "arxiv" ? "arXiv" : "NTRS"} search failed.`));
      return data;
    },
  });
}

/** The BibTeX entry of one paper, for copying. */
export async function paperBibtex(id: number): Promise<string> {
  const response = await fetch(`/api/v1/library/export.bib?ids=${id}`);
  if (!response.ok) throw new LibraryError("The BibTeX entry could not be made.");
  return response.text();
}
