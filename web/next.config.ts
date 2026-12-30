import path from "node:path";
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  /* config options here */
  // lib/manifest.ts reads ../config/manifest.json at runtime via fs.readFile — a path Next's
  // serverless file tracer can't see statically, so without this it's silently left out of the
  // deployed function bundle (ENOENT in production only, works fine in `next dev`/local `next
  // build` since the whole repo is on disk there). Tracing globs can't use ".." (Turbopack
  // rejects it), so the trace root is moved up to the monorepo root first.
  outputFileTracingRoot: path.join(__dirname, ".."),
  outputFileTracingIncludes: {
    "/**": ["config/**"],
  },
  // Disabled: this scaffold's views (Operations/Engineering) read Supabase directly in Server
  // Components with no Suspense boundaries yet — Next 16's cacheComponents mode requires one
  // around every dynamic data access. Revisit alongside T062's polish pass.
  turbopack: {
    root: __dirname,
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
