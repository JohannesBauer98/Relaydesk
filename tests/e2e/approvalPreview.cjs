const { assert, origin, state, mock } = require("./console.cjs");

module.exports = async function approvalPreview(browser) {
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.clock.setFixedTime(new Date("2026-12-22T10:00:00Z"));
  const approval = {
    requester: 2, stage: 1, proposal: "Example <Domain>", fingerprint: "test",
    rule: {
      mode: "continue", reviewers: ["user:1"], recipients: ["user:3"], escalators: [],
      action: "Check tab", instructions: "Verify <host> before continuing.", on_timeout: "escalate",
    },
  };
  const run = {
    id: 8, agent_id: 3, input: "Read title", actor: "requester", source: "manual", approval,
    status: "awaiting_approval", approval_until: "2026-12-22T10:15:00Z",
  };
  const data = {
    ...state, runs: [run], me: { id: 1, username: "reviewer", role: "admin", workspace_id: 7 },
    approval_keys: ["user:1"], agents: [{ id: 3, name: "VM <test>", online: true, enabled: true }],
  };
  const pixel = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=", "base64");
  let reads = 0, status = 200;
  await page.route("**/*", (route, req) => {
    const path = new URL(req.url()).pathname.replace("/api/workspaces/7/", "/api/");
    if (path === "/api/state") return route.fulfill({ json: data });
    if (path === "/api/runs/8/events") return route.fulfill({ json: [] });
    if (path === "/api/runs/8/approval/preview") {
      assert.ok(req.url().includes("/api/workspaces/7/"));
      reads++;
      if (status !== 200) return route.fulfill({ status, json: { detail: "Private error" } });
      return route.fulfill({ body: pixel, contentType: "image/png",
        headers: { "cache-control": "private, no-store" } });
    }
    return mock(route, req);
  });
  const button = name => page.getByRole("button", { name, exact: true });
  const refresh = () => button("Refresh").click();
  const show = button("Show screenshot");
  const inline = page.locator(".approval-frame img");
  const enlarged = page.locator("dialog img");
  await page.goto(origin + "/#runs/8");
  await show.waitFor();
  await page.getByText("VM <test> connected").waitFor();
  await page.getByText("15:00", { exact: true }).waitFor();
  assert.equal(reads, 0);
  await show.press("Enter");
  await inline.waitFor();
  const frame = await inline.boundingBox();
  const steps = page.locator(".approval-decision");
  assert.ok(frame.x + frame.width <= (await steps.boundingBox()).x);
  await button("Enlarge").press("Enter");
  await enlarged.waitFor();
  assert.ok((await enlarged.boundingBox()).width > frame.width);
  await button("Actual size").click();
  assert.equal((await enlarged.boundingBox()).width, 1);
  await button("Actual size").click();
  await page.keyboard.press("Escape");
  await inline.waitFor();
  assert.ok(await button("Enlarge").evaluate(b => b === document.activeElement));
  await refresh();
  await button("Hide").click();
  assert.equal(await inline.count(), 0);
  assert.equal(reads, 1);
  assert.ok(await show.evaluate(b => b === document.activeElement));

  // Failed reads must not reveal server text or affect the decision controls.
  for (status of [403, 404]) {
    await show.click();
    await page.getByText(/Screenshot unavailable/).waitFor();
    assert.equal(await inline.count(), 0);
    assert.equal(await page.getByText("Private error").count(), 0);
    assert.ok(await button("Reject").isEnabled());
  }
  assert.equal(reads, 3);
  status = 200;
  await show.click();
  await inline.waitFor();
  for (const width of [320, 390]) {
    await page.setViewportSize({ width, height: 844 });
    const image = await inline.boundingBox();
    assert.ok(image.y + image.height <= (await steps.boundingBox()).y);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  }

  // A server-side handoff must also remove a screenshot in the separate dialog.
  await button("Enlarge").click();
  await enlarged.waitFor();
  approval.stage = 2;
  await page.evaluate(() => window.dispatchEvent(new Event("relaydesk:refresh")));
  await page.locator("dialog").waitFor({ state: "hidden" });
  assert.equal(await page.locator(".approval-frame, .approval-preview").count(), 0);
  assert.equal(await button("Approve & continue").count(), 0);

  // The requester can view a stage without having decision rights.
  approval.requester = 1;
  await refresh();
  await show.waitFor();
  assert.equal(await button("Approve & continue").count(), 0);
  const previewURL = /\/approval\/preview\?/;
  const delayed = page.waitForResponse(previewURL);
  await page.route(previewURL, async route => {
    await inline.waitFor({ state: "detached" });
    await route.fulfill({ body: pixel, contentType: "image/png" });
  }, { times: 1 });
  await show.click();
  await page.getByText("Loading screenshot…").waitFor();
  await button("Hide").click();
  await delayed;
  await show.waitFor();
  assert.equal(await inline.count(), 0);

  await show.click();
  await inline.waitFor();
  await button("Enlarge").click();
  await enlarged.waitFor();
  await page.clock.setFixedTime(new Date(run.approval_until));
  await page.getByText("00:00", { exact: true }).waitFor();
  assert.equal(await page.locator("dialog").isVisible(), false);
  assert.equal(await page.locator(".approval-frame, .approval-preview").count(), 0);
  assert.deepEqual(errors, []);
  await page.close();
};
