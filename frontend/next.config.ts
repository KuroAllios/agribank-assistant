import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Plain static files, served by the local API (backend/app/main.py). Pages that take an id
  // read it from the query string (/chat/?id=...), as static export has no dynamic routes.
  output: "export",
  trailingSlash: true,
  images: { unoptimized: true },
  devIndicators: { position: "bottom-right" },
  // Development: `next dev` proxies /api to the local API.
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `${process.env.API_URL ?? "http://127.0.0.1:8020"}/api/:path*`,
      },
    ];
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
