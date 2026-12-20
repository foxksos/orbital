import { describe, expect, it } from "vitest";
import {
  FORWARDED_REQUEST_HEADERS,
  FORWARDED_RESPONSE_HEADERS,
  apiBaseUrl,
  hasRequestBody,
  pickHeaders,
  upstreamUrl,
} from "./proxy";

describe("upstreamUrl", () => {
  const base = "http://api:8000";

  it("forwards health and versioned API paths with the query string", () => {
    expect(upstreamUrl(base, ["health"], "")?.href).toBe("http://api:8000/health");
    expect(upstreamUrl(`${base}/`, ["v1", "maneuvers", "hohmann"], "?units=si")?.href).toBe(
      "http://api:8000/v1/maneuvers/hohmann?units=si",
    );
  });

  it("rejects paths outside the allowlist", () => {
    expect(upstreamUrl(base, [], "")).toBeNull();
    expect(upstreamUrl(base, ["docs"], "")).toBeNull();
    expect(upstreamUrl(base, ["openapi.json"], "")).toBeNull();
  });

  it("rejects traversal and empty segments", () => {
    expect(upstreamUrl(base, ["v1", "..", "docs"], "")).toBeNull();
    expect(upstreamUrl(base, ["v1", ""], "")).toBeNull();
  });

  it("re-encodes decoded segments so they cannot add path levels", () => {
    expect(upstreamUrl(base, ["v1", "a/b"], "")?.pathname).toBe("/v1/a%2Fb");
  });
});

describe("apiBaseUrl", () => {
  it("defaults to the local API and honors ORBITAL_API_URL", () => {
    expect(apiBaseUrl({})).toBe("http://127.0.0.1:8000");
    expect(apiBaseUrl({ ORBITAL_API_URL: " http://api:8000 " })).toBe("http://api:8000");
  });
});

describe("pickHeaders", () => {
  it("keeps only allowlisted headers", () => {
    const picked = pickHeaders(
      new Headers({ "content-type": "application/json", cookie: "secret=1" }),
      ["content-type", "accept"],
    );
    expect([...picked.keys()]).toEqual(["content-type"]);
  });
});

describe("request bodies", () => {
  it("are streamed only for methods that carry one", () => {
    expect(["POST", "PUT", "PATCH", "patch"].map(hasRequestBody)).toEqual([true, true, true, true]);
    expect(["GET", "HEAD", "DELETE", "OPTIONS"].map(hasRequestBody)).toEqual([false, false, false, false]);
  });
});

describe("forwarded request headers", () => {
  it("tell the API whether the browser's request came from another site", () => {
    const picked = pickHeaders(new Headers({ "sec-fetch-site": "cross-site", cookie: "x=1" }), FORWARDED_REQUEST_HEADERS);
    expect(picked.get("sec-fetch-site")).toBe("cross-site");
    expect(picked.get("cookie")).toBeNull();
  });
});

describe("forwarded response headers", () => {
  it("carry download names, never cookies", () => {
    expect(FORWARDED_RESPONSE_HEADERS).toContain("content-disposition");
    expect(FORWARDED_RESPONSE_HEADERS).not.toContain("set-cookie");
  });
});
