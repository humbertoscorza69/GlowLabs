import type { NextConfig } from "next";

const config: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  // Dev server only accepts requests addressed to loopback names.
  allowedDevOrigins: ["127.0.0.1", "localhost"],
};

export default config;
