import type { NextConfig } from "next";
import path from "node:path";

const repoRoot = path.resolve(process.cwd(), "../..");
const nextConfig: NextConfig = {
  // A static site: every page and route is made as it builds, into out/, which the Worker serves as its
  // assets (wrangler.jsonc). Its redirects, its headers and its pages' Markdown addresses are files beside them
  // (src/app/%5Fredirects, src/app/%5Fheaders, scripts/markdown-pages.mjs).
  output: "export",
  allowedDevOrigins: ["127.0.0.1"],
  outputFileTracingRoot: repoRoot,
  transpilePackages: ["@cad/core"],
  // No image service: an image is served as the file it is.
  images: { unoptimized: true },
  turbopack: { root: repoRoot },
};
export default nextConfig;
