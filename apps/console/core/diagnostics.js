// Only fixed codes and bounded metadata go to developer tools. Never log the
// exception, request URL, response body or browser event.
const codes = new Set([
  "AUTH_DENIED", "REQUEST_FAILED", "NETWORK_TIMEOUT", "NETWORK_ERROR",
  "INVALID_RESPONSE", "SCRIPT_ERROR", "PROMISE_ERROR", "SSO_FAILED",
]);

export function record(code, status, id, duration) {
  if (!codes.has(code)) return;
  const entry = {
    schema: 1, source: "console", utc: new Date().toISOString(), code, level: "WARN",
  };
  if (Number.isInteger(status) && status >= 100 && status <= 599) entry.status = status;
  if (Number.isFinite(duration) && duration >= 0) entry.duration_ms = Math.round(duration);
  if (typeof id === "string" && /^[a-f0-9]{32}$/.test(id)) entry.request_id = id;
  console.warn("Relaydesk", JSON.stringify(entry));
}
