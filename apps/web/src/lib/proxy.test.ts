import { describe, expect, it } from "vitest";
import { apiBaseUrl, pickHeaders, upstreamUrl } from "./proxy";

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
