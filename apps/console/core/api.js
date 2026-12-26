import { record } from "./diagnostics.js";
import { session } from "./state.js";

export function endpoint(path) {
  const ws = new URLSearchParams(location.search).get("workspace") || session.me?.workspace_id;
  const local = ws && /^\d{1,9}$/.test(ws) &&
    !/^\/(identity|login|logout|me|password|workspaces|users|settings\/mail|sso)(\/|$)/.test(path);
  return "/api" + (local ? "/workspaces/" + ws : "") + path;
}

export class MfaRequired extends Error {}

async function api(path, body, method = body ? "POST" : "GET") {
  const epoch = session.epoch;
  const started = performance.now();
  const res = await fetch(endpoint(path), {
    method,
    cache: "no-store",
    credentials: "same-origin",
    headers: body
      ? { "Content-Type": "application/json", "X-Relaydesk": "1" }
      : {},
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(20000),
  }).catch(error => {
    if (epoch === session.epoch) record(error.name === "TimeoutError" ? "NETWORK_TIMEOUT" : "NETWORK_ERROR");
    throw error;
  });
  if (epoch !== session.epoch) throw new Error("Session changed.");
  if (path === "/login" && res.status === 401 && res.headers.get("X-Relaydesk-MFA") === "required")
    throw new MfaRequired("Verification required");
  if (!res.ok) record([401, 403].includes(res.status) ? "AUTH_DENIED" : "REQUEST_FAILED",
    res.status, res.headers.get("X-Request-ID"), performance.now() - started);
  if (res.status === 401 && path !== "/login" && path !== "/sso/config") {
    window.dispatchEvent(new Event("relaydesk:unauthorized"));
    throw new Error("Please sign in again.");
  }
  if (res.status === 403 && path.startsWith("/state?")) {
    window.dispatchEvent(new Event("relaydesk:revoked"));
    throw new Error("Workspace access changed.");
  }
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    const detail = data?.detail;
    throw new Error(
      Array.isArray(detail)
        ? detail.map((x) => `${x.loc.slice(1).join(" ")} ${x.msg}`).join(". ")
        : detail || `Request failed (${res.status})`,
    );
  }
  if (res.status === 204) return null;
  let data;
  try {
    data = await res.json();
  } catch {
    record("INVALID_RESPONSE");
    throw new TypeError("Unreadable response from the console.");
  }
  if (epoch !== session.epoch) throw new Error("Session changed.");
  return data;
}

export { api };
