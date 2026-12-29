import type { NextConfig } from "next";

// `next build` writes plain files to out/, which FastAPI serves.
// `next dev` runs on its own port and passes API calls on to FastAPI.
const nextConfig: NextConfig =
  process.env.NODE_ENV === "production"
    ? { output: "export" }
    : {
        async rewrites() {
          return ["/api/:path*", "/health"].map((source) => ({ source, destination: `http://127.0.0.1:8000${source}` }));
        },
      };

export default nextConfig;
