import { session } from "./state.js";

async function api(path, body, method = body ? "POST" : "GET") {
  const epoch = session.epoch;
  const res = await fetch("/api" + path, {
    method,
    cache: "no-store",
    credentials: "same-origin",
    headers: body
      ? { "Content-Type": "application/json", "X-Relaydesk": "1" }
      : {},
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(20000),
  });
  if (epoch !== session.epoch) throw new Error("Session changed.");
  if (res.status === 401 && path !== "/login" && path !== "/sso/config") {
    window.dispatchEvent(new Event("relaydesk:unauthorized"));
    throw new Error("Please sign in again.");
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
    throw new TypeError("Unreadable response from the console.");
  }
  if (epoch !== session.epoch) throw new Error("Session changed.");
  return data;
}

export { api };
