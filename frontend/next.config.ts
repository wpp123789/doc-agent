import type { NextConfig } from "next";

if (
  process.env.NODE_ENV === "production" &&
  process.env.NEXT_PUBLIC_ENABLE_UPLOAD === "true" &&
  !process.env.NEXT_PUBLIC_BACKEND_URL
) {
  throw new Error("Set NEXT_PUBLIC_BACKEND_URL: uploads need it in production.");
}

const nextConfig: NextConfig = {
  /* config options here */
  cacheComponents: true,
  partialPrefetching: true,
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
