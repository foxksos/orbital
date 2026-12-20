import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { EMPTY_SEARCH, exportHref, problemMessage } from "./api";
import LibraryView from "./LibraryView";

interface Call {
  method: string;
  path: string;
  search: string;
  body: unknown;
}

const PAPER = {
  id: 7,
  title: "Simple proof of the global optimality of the Hohmann transfer",
  authors: ["Yuen, C."],
  tags: ["classics"],
  abstract: "A short proof.",
  year: 1992,
  published: "1992-08-01",
  venue: "Journal of Guidance, Control, and Dynamics",
  doi: null,
  doi_url: null,
  arxiv_id: null,
  ntrs_id: "19920064136",
  report_number: null,
  source: "ntrs",
  source_url: "https://ntrs.nasa.gov/citations/19920064136",
  has_pdf: false,
  pages: null,
  text_status: "no_text",
  text_source: null,
  license: "Cite NASA STI Compliance and Distribution Services as the source.",
  copyright: "Copyright may apply (for example, a journal's); check before reusing. (NTRS: OTHER)",
  notes: "",
  added_at: "2026-12-20T00:00:00Z",
  updated_at: "2026-12-20T00:00:00Z",
  fetch_id: 3,
};

const SUMMARY = {
  id: 7,
  title: PAPER.title,
  authors: PAPER.authors,
  year: 1992,
  source: "ntrs",
  venue: PAPER.venue,
  tags: ["classics"],
  has_pdf: false,
  text_status: "no_text",
  snippet: [
    { text: "the global optimality of the ", match: false },
    { text: "Hohmann transfer", match: true },
  ],
};

let calls: Call[] = [];
let summaries: (typeof SUMMARY)[] = [SUMMARY];
let arxivInLibrary: { in_library: number | null; in_library_has_pdf: boolean } = { in_library: null, in_library_has_pdf: false };
let stats = { total: 1, by_source: { ntrs: 1 }, year_min: 1992, year_max: 1992, tags: [{ tag: "classics", count: 1 }] };
let paper: Record<string, unknown> = { ...PAPER };

function stubApi() {
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      // openapi-fetch passes a Request; uploads pass (url, init) with a File body,
      // which jsdom cannot put into a Request.
      const isRequest = input instanceof Request;
      const url = new URL(isRequest ? input.url : String(input), "http://localhost");
      const method = isRequest ? input.method : (init?.method ?? "GET");
      const request = { method };
      let text = "";
      if (isRequest && method !== "GET" && method !== "DELETE") text = await input.clone().text();
      else if (init?.body instanceof Blob) text = await init.body.text();
      else if (typeof init?.body === "string") text = init.body;
      let body: unknown = text;
      try {
        body = text ? JSON.parse(text) : null;
      } catch {
        // a PDF upload
      }
      calls.push({ method: request.method, path: url.pathname, search: url.search, body });
      const path = url.pathname;
      if (path === "/api/v1/library/stats") return Response.json(stats);
      if (path === "/api/v1/library/papers" && request.method === "GET") {
        const offset = Number(url.searchParams.get("offset") ?? 0);
        const limit = Number(url.searchParams.get("limit") ?? 25);
        const all = stats.total ? summaries : [];
        return Response.json({ papers: all.slice(offset, offset + limit), total: all.length, limit, offset });
      }
      if (path === "/api/v1/library/papers/9" && request.method === "GET") {
        return Response.json({ ...PAPER, id: 9, title: "A second paper on lunar orbits" });
      }
      if (path === "/api/v1/library/papers/7" && request.method === "GET") return Response.json(paper);
      if (path === "/api/v1/library/papers/7" && request.method === "PATCH") {
        paper = { ...paper, ...(body as object) };
        return Response.json(paper);
      }
      if (path === "/api/v1/library/papers/7" && request.method === "DELETE") return new Response(null, { status: 204 });
      if (path === "/api/health") {
        return Response.json({ status: "ok", service: "orbital-api", version: "0.1.0", native_core: true, dependencies: [], storage: { ok: true, schema_version: 2 } });
      }
      if (path === "/api/v1/library/import/pdf") {
        return Response.json({ paper_id: 7, created: true, message: "added: text extracted from 2 pages" }, { status: 201 });
      }
      if (path === "/api/v1/library/arxiv/search") {
        return Response.json({
          total: 1,
          results: [
            {
              arxiv_id: "2508.03466",
              title: "A Genetic Algorithm Framework",
              authors: ["Phuc Hao Do", "Tran Duc Le"],
              year: 2025,
              abstract: "Orbital maneuver planning…",
              primary_category: "astro-ph.EP",
              abs_url: "https://arxiv.org/abs/2508.03466",
              ...arxivInLibrary,
            },
          ],
        });
      }
      if (path === "/api/v1/library/import/arxiv") {
        return Response.json({ paper_id: 8, created: true, message: "added from arXiv, with its PDF (12 pages)" }, { status: 201 });
      }
      if (path === "/api/v1/library/ntrs/search") {
        return Response.json(
          { detail: [{ type: "source_refused", loc: [], msg: "NASA Technical Reports Server is paused: HTTP 503" }] },
          { status: 429, headers: { "retry-after": "120" } },
        );
      }
      return new Response("not found", { status: 404 });
    }),
  );
}

function renderLibrary() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <LibraryView />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  stats = { total: 1, by_source: { ntrs: 1 }, year_min: 1992, year_max: 1992, tags: [{ tag: "classics", count: 1 }] };
  paper = { ...PAPER };
  summaries = [SUMMARY];
  arxivInLibrary = { in_library: null, in_library_has_pdf: false };
  window.history.replaceState(null, "", "/library");
  stubApi();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("library helpers", () => {
  it("builds the export link from the filters", () => {
    expect(exportHref(EMPTY_SEARCH)).toBe("/api/v1/library/export.bib");
    expect(exportHref({ ...EMPTY_SEARCH, q: "hohmann", yearFrom: "1990", yearTo: "19x" })).toBe(
      "/api/v1/library/export.bib?q=hohmann&year_from=1990",
    );
  });

  it("reads the API's problem messages", () => {
    expect(problemMessage({ detail: [{ msg: "paused" }] }, "x")).toBe("paused");
    expect(problemMessage(undefined, "fallback")).toBe("fallback");
  });
});

describe("LibraryView", () => {
  it("invites the first import when the library is empty", async () => {
    stats = { total: 0, by_source: {}, year_min: null, year_max: null, tags: [] } as never;
    renderLibrary();
    expect(await screen.findByTestId("library-empty")).toHaveTextContent("The library is empty.");
  });

  it("lists matches with highlighted words and opens a paper", async () => {
    renderLibrary();
    const result = await screen.findByTestId("library-result");
    expect(within(result).getByText("Hohmann transfer").tagName).toBe("MARK");
    expect(screen.getByTestId("library-stats")).toHaveTextContent("1 paper · 1 NASA NTRS");
    fireEvent.click(within(result).getByRole("button", { name: /Simple proof/ }));
    const detail = await screen.findByTestId("paper-detail");
    expect(detail).toHaveTextContent("(NTRS: OTHER)");
    expect(within(detail).getByRole("link", { name: "NTRS record" })).toHaveAttribute(
      "href",
      "https://ntrs.nasa.gov/citations/19920064136",
    );
    expect(window.location.search).toBe("?paper=7");
  });

  it("searches as you type, with filters", async () => {
    renderLibrary();
    await screen.findByTestId("library-result");
    fireEvent.change(screen.getByRole("searchbox", { name: "Search the library" }), { target: { value: "optimality" } });
    fireEvent.change(screen.getByRole("combobox", { name: "Source" }), { target: { value: "ntrs" } });
    await waitFor(() =>
      expect(calls.some((c) => c.path === "/api/v1/library/papers" && c.search.includes("q=optimality") && c.search.includes("source=ntrs"))).toBe(true),
    );
  });

  it("pages through long result lists a page at a time", async () => {
    summaries = Array.from({ length: 30 }, (_, i) => ({ ...SUMMARY, id: 100 + i, title: `Paper ${i}` }));
    renderLibrary();
    await waitFor(() => expect(screen.getAllByTestId("library-result")).toHaveLength(25));
    fireEvent.click(screen.getByRole("button", { name: "Show more" }));
    await waitFor(() => expect(screen.getAllByTestId("library-result")).toHaveLength(30));
    expect(screen.queryByRole("button", { name: "Show more" })).toBeNull();
    const pages = calls.filter((c) => c.path === "/api/v1/library/papers").map((c) => new URLSearchParams(c.search));
    expect(pages.every((q) => q.get("limit") === "25")).toBe(true);
    expect(pages.map((q) => q.get("offset"))).toContain("25");
  });

  it("closes an open edit form when another paper is chosen", async () => {
    summaries = [SUMMARY, { ...SUMMARY, id: 9, title: "A second paper on lunar orbits" }];
    renderLibrary();
    const [first, second] = await screen.findAllByTestId("library-result");
    fireEvent.click(within(first!).getByRole("button", { name: /Simple proof/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Edit details" }));
    expect(screen.getByRole("form", { name: "Edit details" })).toBeInTheDocument();
    fireEvent.click(within(second!).getByRole("button", { name: /second paper/ }));
    expect(await screen.findByRole("heading", { name: "A second paper on lunar orbits" })).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "Edit details" })).toBeNull();
  });

  it("saves tags and notes, and removes a paper after confirming", async () => {
    window.history.replaceState(null, "", "/library?paper=7");
    renderLibrary();
    const detail = await screen.findByTestId("paper-detail");
    fireEvent.change(within(detail).getByRole("textbox", { name: "Add a tag" }), { target: { value: "To Read" } });
    fireEvent.click(within(detail).getByRole("button", { name: "Add" }));
    await waitFor(() =>
      expect(calls.filter((c) => c.method === "PATCH").map((c) => c.body)).toContainEqual({ tags: ["classics", "to read"] }),
    );
    fireEvent.change(within(detail).getByRole("textbox", { name: "Notes" }), { target: { value: "Cite in chapter 2" } });
    fireEvent.click(within(detail).getByRole("button", { name: "Save notes" }));
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH" && (c.body as { notes?: string }).notes === "Cite in chapter 2")).toBe(true));
    vi.spyOn(window, "confirm").mockReturnValue(true);
    fireEvent.click(within(detail).getByRole("button", { name: "Remove from library" }));
    await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.path === "/api/v1/library/papers/7")).toBe(true));
  });
});

describe("adding papers", () => {
  it("uploads PDFs as the request body", async () => {
    renderLibrary();
    fireEvent.click(await screen.findByRole("button", { name: "Add papers" }));
    const file = new File(["%PDF-1.4 test"], "notes.pdf", { type: "application/pdf" });
    fireEvent.change(screen.getByLabelText("Choose PDF files"), { target: { files: [file] } });
    expect(await screen.findByTestId("import-outcomes")).toHaveTextContent("notes.pdf: added: text extracted from 2 pages");
    const upload = calls.find((c) => c.path === "/api/v1/library/import/pdf");
    expect(upload?.search).toBe("?filename=notes.pdf");
    expect(upload?.body).toBe("%PDF-1.4 test");
  });

  it("searches arXiv and adds a paper with its PDF", async () => {
    renderLibrary();
    fireEvent.click(await screen.findByRole("button", { name: "Add papers" }));
    fireEvent.click(screen.getByRole("tab", { name: "arXiv" }));
    fireEvent.change(screen.getByRole("searchbox", { name: "Search arXiv" }), { target: { value: "bi-elliptic" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    const results = await screen.findByTestId("arxiv-results");
    fireEvent.click(within(results).getByRole("button", { name: "Add" }));
    expect(await screen.findByTestId("import-outcomes")).toHaveTextContent("added from arXiv, with its PDF (12 pages)");
    expect(calls.find((c) => c.path === "/api/v1/library/import/arxiv")?.body).toEqual({ arxiv_id: "2508.03466", with_pdf: true });
  });

  it("shows a source's refusal in its own words", async () => {
    renderLibrary();
    fireEvent.click(await screen.findByRole("button", { name: "Add papers" }));
    fireEvent.click(screen.getByRole("tab", { name: "NASA NTRS" }));
    fireEvent.change(screen.getByRole("searchbox", { name: "Search NASA NTRS" }), { target: { value: "lunar" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("NASA Technical Reports Server is paused: HTTP 503");
    fireEvent.click(screen.getByRole("button", { name: "Search" })); // the same words again
    await waitFor(() => expect(calls.filter((c) => c.path === "/api/v1/library/ntrs/search")).toHaveLength(2));
  });

  it("offers the PDF of a paper that is here without one", async () => {
    arxivInLibrary = { in_library: 8, in_library_has_pdf: false };
    renderLibrary();
    fireEvent.click(await screen.findByRole("button", { name: "Add papers" }));
    fireEvent.click(screen.getByRole("tab", { name: "arXiv" }));
    fireEvent.change(screen.getByRole("searchbox", { name: "Search arXiv" }), { target: { value: "genetic" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    const results = await screen.findByTestId("arxiv-results");
    fireEvent.click(within(results).getByRole("button", { name: "Add PDF" }));
    await waitFor(() =>
      expect(calls.find((c) => c.path === "/api/v1/library/import/arxiv")?.body).toEqual({ arxiv_id: "2508.03466", with_pdf: true }),
    );
  });
});
