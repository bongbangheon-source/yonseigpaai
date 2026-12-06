import type { NextConfig } from "next";

const api = (process.env.STUDENT_API_ORIGIN ?? "http://127.0.0.1:8000").replace(/\/$/, "");
if (process.env.APP_ENV === "production") {
  const origin = new URL(api);
  if (origin.protocol !== "https:" || origin.username || origin.password ||
      origin.pathname !== "/" || origin.search || origin.hash ||
      ["localhost", "127.0.0.1", "[::1]"].includes(origin.hostname)) {
    throw new Error("Production requires STUDENT_API_ORIGIN to be an HTTPS backend origin");
  }
}
const config: NextConfig = {
  agentRules: false,
  env: {
    NEXT_PUBLIC_STUDENT_STORAGE_UPLOAD:
      process.env.APP_ENV === "production" || process.env.NEXT_PUBLIC_STUDENT_STORAGE_UPLOAD === "1" ? "1" : "0",
  },
  async rewrites() {
    return [{ source: "/api/v1/:path*", destination: `${api.replace(/\/$/, "")}/v1/:path*` }];
  },
};

export default config;
