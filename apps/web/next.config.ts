import type { NextConfig } from "next";

const config: NextConfig = {
  reactStrictMode: true,
  // An isolated test stack builds into its own directory, so it never
  // replaces the build a running application is serving (scripts\e2e.ps1 -Isolated).
  distDir: process.env.GLOWLABS_WEB_DIST_DIR || ".next",
  poweredByHeader: false,
  // Dev server only accepts requests addressed to loopback names.
  allowedDevOrigins: ["127.0.0.1", "localhost"],
};

export default config;
