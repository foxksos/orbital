/** Research reports (docs/adr/0013): the API makes a zip that carries its own inputs. */
"use client";

import { useMutation } from "@tanstack/react-query";
import { createApiClient } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { problemMessage } from "@/library/api";

export type ReportSpec = components["schemas"]["SatelliteSpec"] | components["schemas"]["PopulationSpec"];

/** The file name the API gave in Content-Disposition, or a plain one. */
export function fileName(disposition: string | null): string {
  return /filename="([\w.-]+)"/.exec(disposition ?? "")?.[1] ?? "orbital-report.zip";
}

function save(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  // Some browsers start reading the blob well after the click: keep it a minute.
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

/** Make a report and hand it to the browser as a download; resolves to its file name. */
export function useCreateReport() {
  return useMutation({
    mutationFn: async (spec: ReportSpec) => {
      const { data, error, response } = await createApiClient().POST("/v1/reports", { body: spec, parseAs: "blob" });
      if (!data) throw new Error(problemMessage(error, "The report could not be made."));
      const name = fileName(response.headers.get("content-disposition"));
      save(data as unknown as Blob, name);
      return name;
    },
  });
}
