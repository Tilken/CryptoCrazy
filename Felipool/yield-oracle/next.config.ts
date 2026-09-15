import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Permite builds de verificação sem tocar no .next do dev server
  // (ex.: NEXT_DIST_DIR=.next-build npm run build)
  distDir: process.env.NEXT_DIST_DIR || ".next",
};

export default nextConfig;
