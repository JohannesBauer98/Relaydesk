const { assert, origin, state, mock, unsafe } = require("./console.cjs");

module.exports = async function retryRun(browser) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, timezoneId: "UTC" });
  page.setDefaultTimeout(5000);
  const workflow = { id: 7, name: "Check inventory", enabled: true, version: 3 };
  const failed = {
    id: 54, workflow_id: 7, workflow_version: 3, agent_id: 2,
    input: "Check the stock level for SKU 1042.", source: "manual", actor: "demo",
    status: "failed", error: "Could not open the inventory window.",
    created_at: "2026-02-01T10:00:00Z", started_at: "2026-02-01T10:00:01Z",
    finished_at: "2026-02-01T10:00:10Z",
  };
  const me = { username: "demo", role: "admin", permissions: ["run", "content", "audit"] };
  const data = { ...state, me, runs: [failed], workflows: [workflow], agents: [{id: 2, name: "Test PC"}] };
  let posts = 0;
  await page.route("**/*", (route, req) => {
    const path = new URL(req.url()).pathname;
    if (path === "/api/state") return route.fulfill({ json: data });
    if (path.endsWith("/events"))
      return route.fulfill({ json: ["queued", "started", "failed"].map((outcome, i) => ({
        id: i + 1, action: "run." + outcome, actor: "demo", run_id: 54, outcome,
        created_at: [failed.created_at, failed.started_at, failed.finished_at][i], details: {},
      })) });
    if (path === "/api/runs/54/retry") {
      assert.equal(req.method(), "POST");
      assert.deepEqual(req.postDataJSON(), {});
      if (++posts === 1) return route.fulfill({ status: 409, json: { detail: "Workflow disabled" } });
      const next = { id: 55, workflow_id: 7, workflow_version: 3, input: failed.input,
        status: "queued", source: "manual", retry_of: 54 };
      failed.retry_id = next.id;
      data.runs.unshift(next);
      return route.fulfill({ status: 202, json: next });
    }
    if (path === "/api/runs/55") return route.fulfill({ json: data.runs[0] });
    return mock(route, req);
  });
  await page.goto(origin + "/#runs/54");
  await page.waitForSelector("text=run.failed");
  if (process.env.RELAYDESK_RETRY_IMAGE)
    await page.screenshot({path: process.env.RELAYDESK_RETRY_IMAGE});
  const retry = page.getByRole("button", { name: "Retry run" });
  for (const change of [{ status: "uncertain" }, { input: "" }, { workflow_version: 2 }, {}]) {
    const saved = { ...failed };
    Object.assign(failed, change);
    if (!Object.keys(change).length) me.permissions = ["content"];
    await page.reload();
    await page.waitForSelector("h1");
    assert.equal(await retry.count(), 0);
    Object.assign(failed, saved);
  }
  me.permissions = ["run", "content"];
  failed.input = unsafe;
  await page.setViewportSize({ width: 375, height: 760 });
  await page.reload();
  await retry.click();
  assert.equal(await page.locator("dialog pre").textContent(), unsafe);
  assert.equal(await page.locator("dialog script").count(), 0);
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.click("dialog button:text-is('Cancel')");
  assert.equal(posts, 0);
  await retry.click();
  await page.click("dialog .primary");
  await page.waitForSelector('dialog [role=alert]:text-is("Workflow disabled")');
  await page.click("dialog .primary");
  await page.waitForSelector('h1:text-is("Run #55")');
  await page.waitForSelector('dd:text-is("Retry of #54")');
  await page.goBack();
  await page.waitForSelector('a:text-is("View retry #55")');
  assert.equal(await retry.count(), 0);
  assert.equal(posts, 2);
  await page.close();
};
