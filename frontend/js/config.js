/**
 * FLORACARE Frontend Configuration
 * Centralizes API base resolution and shared runtime constants.
 */

function resolveApiBaseUrl() {
  if (typeof window !== "undefined" && window.FLORACARE_CONFIG?.apiBaseUrl) {
    return window.FLORACARE_CONFIG.apiBaseUrl.replace(/\/$/, "");
  }

  const { protocol, hostname, port } = window.location;

  // When served directly via FastAPI on port 8000 (or same-origin deployment), use relative paths.
  if (protocol.startsWith("http") && (port === "8000" || port === "")) {
    return "";
  }

  // Fallback for separate local static servers (e.g., Live Server on :5500) or file:// preview.
  const targetHost = hostname || "127.0.0.1";
  return `http://${targetHost}:8000`;
}

export const APP_CONFIG = Object.freeze({
  appName: "FLORACARE",
  apiBaseUrl: resolveApiBaseUrl(),
  apiV1Prefix: "/api/v1",
  requestTimeoutMs: 12000,
});
