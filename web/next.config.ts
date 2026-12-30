import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  /* config options here */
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
