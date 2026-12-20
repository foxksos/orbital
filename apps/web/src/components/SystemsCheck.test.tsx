import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import type { Health } from "@/lib/api/client";
import { ApiStatusIndicator } from "./ApiStatusIndicator";
import { SystemsCheck } from "./SystemsCheck";

const HEALTHY: Health = {
  status: "ok",
  service: "orbital-api",
  version: "0.1.0",
  native_core: true,
  dependencies: [
    { name: "aerospace-mcp", version: "0.2.0" },
    { name: "fastmcp", version: "4.2.10" },
  ],
  storage: { ok: true, schema_version: 1 },
};

function renderWithQuery(ui: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

function stubFetch(response: () => Response | Promise<Response>) {
  const fetchMock = vi.fn<(request: Request) => Promise<Response>>(async () => response());
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("SystemsCheck", () => {
  it("shows the live API version and dependency versions", async () => {
    const fetchMock = stubFetch(() => Response.json(HEALTHY));

    renderWithQuery(<SystemsCheck />);

    expect(await screen.findByTestId("api-version")).toHaveTextContent("0.1.0");
    expect(screen.getByTestId("api-link-status")).toHaveTextContent(/online/i);
    expect(screen.getByText(/aerospace-mcp 0\.2\.0/)).toBeInTheDocument();
    expect(screen.getByText(/native core operational/)).toBeInTheDocument();
    expect(screen.getByTestId("storage-status")).toHaveTextContent("ready, schema version 1");
    const request = fetchMock.mock.calls[0]?.[0];
    expect(new URL(request!.url).pathname).toBe("/api/health");
  });

  it("reports a degraded core when the API answers 503", async () => {
    stubFetch(() =>
      Response.json({ ...HEALTHY, status: "degraded", native_core: false }, { status: 503 }),
    );

    renderWithQuery(<SystemsCheck />);

    expect(await screen.findByText(/native core unavailable/)).toBeInTheDocument();
    expect(screen.getByTestId("api-link-status")).toHaveTextContent(/degraded/i);
  });

  it("reports offline when the proxy cannot reach the API", async () => {
    stubFetch(() => Response.json({ detail: "The ORBITAL API is unreachable." }, { status: 502 }));

    renderWithQuery(<SystemsCheck />);

    expect(await screen.findByText(/Cannot reach the ORBITAL API/)).toBeInTheDocument();
    expect(screen.getByTestId("api-link-status")).toHaveTextContent(/offline/i);
  });

  it("reports offline when the network request fails", async () => {
    stubFetch(() => Promise.reject(new TypeError("fetch failed")));

    renderWithQuery(<SystemsCheck />);

    expect(await screen.findByText(/fetch failed/)).toBeInTheDocument();
  });
});

describe("ApiStatusIndicator", () => {
  it("announces status with a text label, not color alone", async () => {
    stubFetch(() => Response.json(HEALTHY));

    renderWithQuery(<ApiStatusIndicator />);

    const status = await screen.findByRole("status");
    expect(await screen.findByText("v0.1.0")).toBeInTheDocument();
    expect(status).toHaveTextContent(/API Online/i);
  });
});
