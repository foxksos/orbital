import path from "node:path";
import type { NextConfig } from "next";

// Repository root: the pnpm workspace (and its lockfile) live there.
const repoRoot = path.resolve(process.cwd(), "../..");

/**
 * What a page may load: only this site. Inline scripts stay allowed (Next writes its page data
 * that way, and a nonce would make every page dynamic); nothing here renders HTML from papers
 * or data. `blob:` is for report downloads and three.js textures.
 */
const pagePolicy = [
  "default-src 'self'",
  "script-src 'self' 'unsafe-inline'",
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' blob: data:",
  "font-src 'self' data:",
  "connect-src 'self' blob:",
  "object-src 'none'",
  "base-uri 'none'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

const everywhere = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "no-referrer" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=(), usb=()" },
];

const nextConfig: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  headers: async () => [
    { source: "/:path*", headers: everywhere },
    // Pages only: a PDF from /api opens in the browser's own viewer. `next dev` needs eval.
    ...(process.env.NODE_ENV === "production"
      ? [{ source: "/((?!api/).*)", headers: [{ key: "Content-Security-Policy", value: pagePolicy }] }]
      : []),
  ],
  // Container builds set NEXT_OUTPUT=standalone (apps/web/Dockerfile); local
  // `next start` and the e2e tests use the regular output.
  output: process.env.NEXT_OUTPUT === "standalone" ? "standalone" : undefined,
  outputFileTracingRoot: repoRoot,
  turbopack: { root: repoRoot },
};

export default nextConfig;
