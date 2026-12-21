import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";

// jsdom has no canvas: drawing contexts are absent (charts on canvas draw nothing, as in a
// browser without one), instead of jsdom's "not implemented" error on every call.
Object.defineProperty(HTMLCanvasElement.prototype, "getContext", { value: () => null, configurable: true });

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
