// Settings of the Next.js server. Never import this in a "use client" file.
import "server-only";

const production = process.env.NODE_ENV === "production";

// In production a missing value is an error, already during "next build". It never falls back to
// localhost, because then the site would look fine until the first question.
function read(name: string, localDefault: string): string {
  const value = process.env[name]?.trim();
  if (value) return value;
  if (production) throw new Error(`Set ${name}: it is required in production (see DEPLOY.md).`);
  return localDefault;
}

// Where the Python backend's AG-UI endpoint lives.
export const ADK_AG_UI_URL = read("ADK_AG_UI_URL", "http://localhost:8000/ag-ui");

// Proves to the backend that a request comes from this server.
export const BACKEND_SHARED_SECRET = read("BACKEND_SHARED_SECRET", "");

// The visitor's IP address, for the daily limit. Only a header that Vercel sets itself can be
// trusted: anywhere else the browser could make one up, so there all visitors share one limit.
export function visitorIp(request: Request): string {
  const ip = process.env.VERCEL ? request.headers.get("x-vercel-forwarded-for") : null;
  return ip?.split(",")[0].trim() || "0.0.0.0";
}
