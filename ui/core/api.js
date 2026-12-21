

async function api(path, body, method = body ? "POST" : "GET") {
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
  if (res.status === 401 && path !== "/login" && path !== "/sso/config") {
    window.dispatchEvent(new Event("relaydesk:unauthorized"));
    throw new Error("Please sign in again.");
  }
  const data = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) {
    const detail = data?.detail;
    throw new Error(
      Array.isArray(detail)
        ? detail.map((x) => `${x.loc.slice(1).join(" ")} ${x.msg}`).join(". ")
        : detail || `Request failed (${res.status})`,
    );
  }
  return data;
}

export { api };
