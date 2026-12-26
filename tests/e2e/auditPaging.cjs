const { assert, origin, state, mock } = require("./console.cjs");

module.exports = async function auditPaging(browser) {
  const page = await browser.newPage({ timezoneId: "UTC" });
  page.setDefaultTimeout(8000);
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  const history = [];
  const event = {
    created_at: "2026-03-20T05:30:00Z", actor: "Workspace <test>", target: "fixture",
    action: "openai.completed", workflow_id: 3, agent_id: 6, run_id: 7,
    details: { step: 2, index: 3, duration_ms: 0, total_tokens: 0, http_status: 200,
      actions: ["inspect"], estimated_cost_usd: { input: 0.00001, output: 0.1 },
      request_preview: { content: "<b>redacted</b>" } },
  };
  await page.route("**/*", (route, req) => {
    const { pathname, searchParams } = new URL(req.url());
    if (pathname === "/api/state") return route.fulfill({ json: { ...state, me: { username: "test", role: "admin" } } });
    if (pathname !== "/api/audit") return mock(route, req);
    history.push(Object.fromEntries(searchParams));
    if (searchParams.has("action")) return route.fulfill({ status: 403, json: { detail: "Export unavailable" } });
    if (searchParams.has("before")) return route.fulfill({ json: [{ ...event, id: 1 }] });
    const rows = Array.from({ length: 200 }, (_, i) => ({ ...event, id: 201 - i }));
    return route.fulfill({ json: rows });
  });
  const click = action => page.click(`[data-action="${action}"]`);
  await page.goto(origin + "/#audit");
  await page.locator('[data-action="older"]').waitFor();
  await page.selectOption("#filters [name=range]", "24");
  await page.locator('#audit-export a[href*="since="]').first().waitFor({ state: "attached" });
  const boundary = history.at(-1).since;
  assert.ok(Number.isFinite(Date.parse(boundary)));
  await click("older");
  await page.locator('[data-action="newest"]').waitFor();
  assert.deepEqual(history.at(-1), { since: boundary, before: "2" });
  assert.equal(await page.innerText("#event-count"), "1 event");
  const exports = await page.locator("#audit-export a").evaluateAll(links =>
    links.map(link => Object.fromEntries(new URL(link.href).searchParams)));
  assert.deepEqual(exports, ["csv", "json"].map(format => ({ since: boundary, before: "2", export: format })));
  await page.click("[data-event] summary");
  assert.match(await page.innerText("#history"), /<b>redacted<\/b>/);
  await click("newest");
  await page.locator('[data-action="older"]').waitFor();
  assert.ok(!history.at(-1).before);
  await click("onlyAI");
  await page.getByText("Export unavailable").waitFor();
  assert.equal(history.at(-1).action, "openai.");
  assert.ok(await page.locator("#audit-export").isHidden());
  await click("clearEvents");
  await page.locator('[data-action="older"]').waitFor();
  assert.deepEqual(history.at(-1), {});
  await page.fill("#filters [name=q]", "demo");
  await page.click('#chips [data-remove="q"]');
  assert.equal(await page.evaluate(() => document.activeElement.name), "q");
  await page.selectOption("#filters [name=range]", "custom");
  await page.fill("#filters [name=since]", "2026-03-02T10:00");
  await page.fill("#filters [name=until]", "2026-03-01T10:00");
  await page.getByText("Check the filter values and time range.").waitFor();
  const before = history.length;
  await page.evaluate(async () => (await import("/sync.js")).sync(true));
  assert.equal(history.length, before);
  assert.deepEqual(errors, []);
  await page.close();
};
