const { assert, origin, state, mock } = require("./console.cjs");

module.exports = async function polling(browser) {
  const page = await browser.newPage();
  page.setDefaultTimeout(5000);
  const data = { ...state, revision: "v1", me: { username: "test", role: "viewer" } };
  await page.route("**/*", (route, req) => {
    const { pathname } = new URL(req.url());
    if (pathname === "/api/state") return route.fulfill({ json: data });
    if (pathname === "/api/runs/99")
      return route.fulfill({ status: 404, json: { detail: "No such run" } });
    return mock(route, req);
  });
  await page.goto(origin + "/#runs/99");
  await page.getByText("No such run").waitFor();
  // Hold a response at each await point while a forced refresh overtakes it.
  // A stale success or failure must not change the new view or its online status.
  const results = await page.evaluate(async data => {
    const { session, view } = await import("/core/state.js");
    const { sync, fetchOutside } = await import("/sync.js");
    const { render } = await import("/router.js");
    const original = window.fetch;
    const results = [];
    try {
      for (const stage of ["run", "state", "me", "error"]) {
        let resume, started;
        const held = new Promise(resolve => { resume = resolve; });
        const pending = new Promise(resolve => { started = resolve; });
        window.fetch = async path => {
          if (stage === "me" && path.startsWith("/api/state"))
            return Response.json({ ...data, me: null });
          started(path);
          return held;
        };
        const before = session.syncId;
        const older = stage === "run" ? fetchOutside(99, before) : sync();
        const path = await pending;
        if (stage !== "run") await sync();
        const generation = session.syncId;
        history.replaceState(null, "", "#workflows");
        render();
        window.fetch = async () => Response.json({ ...data, revision: stage });
        await sync(true);
        resume(stage === "error" ? new Response("", { status: 500 }) :
          Response.json(stage === "run" ? { id: 99 } : stage === "me" ? { username: "stale" } : data));
        await older;
        results.push([path.split("?")[0], generation - before, session.state.revision,
          session.me.username, view.outsideRun, session.loading, document.querySelector("#offline").hidden]);
      }
    } finally { window.fetch = original; }
    return results;
  }, data);
  assert.deepEqual(results, [
    ["/api/runs/99", 0, "run", "test", null, false, true],
    ["/api/state", 1, "state", "test", null, false, true],
    ["/api/me", 1, "me", "test", null, false, true],
    ["/api/state", 1, "error", "test", null, false, true],
  ]);
  await page.evaluate(() => window.dispatchEvent(new Event("relaydesk:unauthorized")));
  await page.getByText(/Session expired/).waitFor();
  assert.equal(await page.locator(".workspace").count(), 0);
  await page.close();
};
