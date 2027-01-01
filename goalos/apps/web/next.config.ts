import type { NextConfig } from "next";

const API_PROXY = process.env.GOALOS_API_PROXY || "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  output: "standalone",
  distDir: process.env.GOALOS_NEXT_PREVIEW === "1" ? ".next-preview" : ".next",
  reactStrictMode: true,
  // 关闭左下角 Next.js 开发指示器（Route / Turbopack 等）
  devIndicators: false,
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${API_PROXY}/api/:path*` },
      { source: "/health", destination: `${API_PROXY}/health` },
    ];
  },
};

export default nextConfig;
