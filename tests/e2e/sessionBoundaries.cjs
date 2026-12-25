const { assert, origin, state, mock } = require("./console.cjs");

module.exports = async function sessionBoundaries(browser) {
  const page = await browser.newPage();
  page.setDefaultTimeout(5000);
  const logs = [];
  page.on("console", message => {
    if (message.text().startsWith("Relaydesk ")) logs.push(message.text());
  });
  const data = { ...state, idle_minutes: 5, me: { username: "test", role: "admin" } };
  let online = false;
  let activity = 0;
  let revoked = false;
  await page.route("**/*", (route, req) => {
    const { pathname } = new URL(req.url());
    if (pathname === "/api/state") {
      if (revoked) return route.fulfill({ status: 403, json: {} });
      return online ? route.fulfill({ json: data }) : route.fulfill({ status: 503, body: "unavailable" });
    }
    if (pathname === "/api/identity/activity") {
      activity++;
      return route.fulfill({ status: activity === 1 ? 500 : 204 });
    }
    if (pathname === "/api/workspaces") return route.fulfill({ json: [] });
    if (pathname === "/api/sso/config") return route.fulfill({ status: 500, json: {} });
    return mock(route, req);
  });
  await page.goto(origin + "/#workflows");
  await page.getByText("Connection failed").waitFor();
  online = true;
  await page.click('[data-action="refresh"]');
  await page.locator("nav").first().waitFor();
  const response = () => page.waitForResponse(r => r.url().endsWith("/identity/activity"));
  const first = page.waitForEvent("console", event => event.text().includes('"status":500'));
  await page.keyboard.press("Shift");
  await first;
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  const second = response();
  await page.keyboard.press("Shift");
  await second;
  await page.keyboard.press("Shift");
  assert.equal(activity, 2);

  const result = await page.evaluate(async () => {
    const { api } = await import("/core/api.js");
    const { session, view } = await import("/core/state.js");
    const { record } = await import("/core/diagnostics.js");
    record("private-fixture");
    window.dispatchEvent(new ErrorEvent("error", { message: "private-fixture" }));
    window.dispatchEvent(new Event("unhandledrejection"));
    const responses = [];
    const fetch = window.fetch;
    try {
      for (const handler of [
        () => Promise.reject(new DOMException("private-fixture", "TimeoutError")),
        () => Promise.reject(new TypeError("disconnected")),
        async () => new Response("broken"),
        async () => new Response(JSON.stringify({ detail: [{ loc: ["body", "title"], msg: "required" }] }), { status: 422 }),
        async () => { session.epoch++; return new Response("{}"); },
        async () => ({ ok: true, json: async () => { session.epoch++; return {}; } }),
      ]) {
        window.fetch = handler;
        try { await api("/fixture"); } catch (error) { responses.push(error.message); }
      }
    } finally { window.fetch = fetch; }
    view.editor = { creating: true, saving: true, dirty: true };
    const prevented = !window.dispatchEvent(new Event("beforeunload", { cancelable: true }));
    history.replaceState(null, "", "#settings");
    window.dispatchEvent(new Event("hashchange"));
    view.editor = null;
    return { responses, prevented, hash: location.hash };
  });
  assert.equal(result.prevented, true);
  assert.equal(result.hash, "#workflows");
  assert.deepEqual(result.responses, ["private-fixture", "disconnected", "Unreadable response from the console.",
    "title required", "Session changed.", "Session changed."]);
  assert.match(logs.join(" "), /NETWORK_TIMEOUT/);
  assert.doesNotMatch(logs.join(" "), /private-fixture/);
  online = false;
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  await page.locator("#offline").waitFor();
  revoked = true;
  await page.evaluate(() => window.dispatchEvent(new Event("relaydesk:refresh")));
  await page.getByText(/No active workspace/).waitFor();
  await page.getByText(/Could not check single sign-on/).waitFor();
  await page.close();
};
