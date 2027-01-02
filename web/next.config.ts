import type { NextConfig } from "next";
import { API, SUPABASE } from "./lib/account";

const dev = process.env.NODE_ENV === "development";
const ours = [API, SUPABASE].filter(Boolean).map((url) => new URL(url!).origin);

// A second line of defence: nothing from other websites runs or loads, data goes only to our own
// API and the login, and no other site can show ours in a frame. 'unsafe-inline' is needed, because
// Next.js puts small scripts in its finished pages.
const policy = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${dev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' blob: data:",
  `connect-src 'self' ${ours.join(" ")}`,
  "object-src 'none'",
  "base-uri 'none'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

const config: NextConfig = {
  poweredByHeader: false,
  turbopack: { root: import.meta.dirname },
  headers: async () => [
    {
      source: "/:path*",
      headers: [
        { key: "Content-Security-Policy", value: policy },
        { key: "X-Content-Type-Options", value: "nosniff" },
      ],
    },
  ],
};

export default config;
