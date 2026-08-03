import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: true,

  // Point Turbopack to the frontend directory so it doesn't
  // try to infer the root from sibling lockfiles.
  turbopack: {
    root: process.cwd(),
  },

  // Proxy API and chat requests to the FastAPI backend.
  // The browser talks to the same origin (port 3000), avoiding CORS issues
  // and the need for port 8000 to be publicly accessible.
  async rewrites() {
    return [
      {
        source: "/chat/:path*",
        destination: `${process.env.NEXT_PUBLIC_CHAT_API_URL || "http://127.0.0.1:8000"}/chat/:path*`,
      },
      {
        source: "/health/:path*",
        destination: `${process.env.NEXT_PUBLIC_CHAT_API_URL || "http://127.0.0.1:8000"}/health/:path*`,
      },
      {
        source: "/history/:path*",
        destination: `${process.env.NEXT_PUBLIC_CHAT_API_URL || "http://127.0.0.1:8000"}/history/:path*`,
      },
    ];
  },
};

export default nextConfig;
