import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

export default defineConfig([
  ...nextVitals,
  ...nextTs,
  {
    // React Three Fiber scene code mutates three.js objects (positions, materials,
    // controls) inside the frame loop and effects: the library's intended pattern.
    // These React Compiler rules assume immutable values; the project does not use
    // the compiler, and its rules stay on everywhere else.
    files: ["src/viewer/**/*.{ts,tsx}"],
    rules: {
      "react-hooks/immutability": "off",
      "react-hooks/refs": "off",
    },
  },
  globalIgnores([
    ".next/**",
    "out/**",
    "next-env.d.ts",
    "src/lib/api/schema.d.ts",
    "playwright-report/**",
    "test-results/**",
  ]),
]);
