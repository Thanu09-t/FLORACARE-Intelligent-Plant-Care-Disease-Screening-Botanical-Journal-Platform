/**
 * FLORACARE Frontend Configuration
 * Centralizes API base resolution and shared runtime constants.
 */

const STATIC_PREVIEW_PORTS = new Set(["5500", "5501", "5502", "3000", "4173", "5173", "5174"]);

function resolveApiBaseUrl() {
  if (typeof window !== "undefined" && window.FLORACARE_CONFIG?.apiBaseUrl) {
    return window.FLORACARE_CONFIG.apiBaseUrl.replace(/\/$/, "");
  }

  const { protocol, hostname, port } = window.location;

  // Separate static dev servers (e.g. VS Code Live Server on :5500) or file:// preview point to :8000.
  if (!protocol.startsWith("http") || STATIC_PREVIEW_PORTS.has(port)) {
    const targetHost = hostname || "127.0.0.1";
    return `http://${targetHost}:8000`;
  }

  // Same-origin deployment (FastAPI on :8000, custom uvicorn port, or production Vercel HTTPS).
  return "";
}

export const APP_CONFIG = Object.freeze({
  appName: "FLORACARE",
  apiBaseUrl: resolveApiBaseUrl(),
  apiV1Prefix: "/api/v1",
  requestTimeoutMs: 25000,
});
