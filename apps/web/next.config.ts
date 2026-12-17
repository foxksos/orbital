import path from "node:path";
import type { NextConfig } from "next";

// Repository root: the pnpm workspace (and its lockfile) live there.
const repoRoot = path.resolve(process.cwd(), "../..");

const nextConfig: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  // Container builds set NEXT_OUTPUT=standalone (apps/web/Dockerfile); local
  // `next start` and the e2e tests use the regular output.
  output: process.env.NEXT_OUTPUT === "standalone" ? "standalone" : undefined,
  outputFileTracingRoot: repoRoot,
  turbopack: { root: repoRoot },
};

export default nextConfig;
