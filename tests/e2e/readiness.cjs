const { assert, origin, state, mock } = require("./console.cjs");

module.exports = async function readiness(browser) {
  const page = await browser.newPage();
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  const machine = { id: 1, name: "Office <Mac>", enabled: true, online: true, platform: "macos",
    agent_version: "0.2.1", compatible: true, availability: "locked", poll_mode: "full" };
  const flow = { id: 1, name: "Review reports", agent_ids: [1, 2], enabled: true, skill_id: 1, timeout: 180 };
  const data = { ...state, me: { username: "demo", role: "admin" }, openai_configured: true,
    server_version: "0.2.1", agents: [machine, { ...machine, id: 2, name: "VM", compatible: false,
      availability: "ready", agent_version: "0.1.0" }],
    skills: [{ id: 1, kind: "computer", name: "Review", instructions: "Read a report." }],
    workflows: [flow] };
  await page.route("**/*", (route, req) => req.url().startsWith(origin + "/api/state?")
    ? route.fulfill({ json: data }) : mock(route, req));
  const refresh = () => page.evaluate(() => window.dispatchEvent(new Event("relaydesk:refresh")));
  await page.goto(origin + "/#workflows");
  await page.getByText(/0\/2 ready · 2 online/).waitFor();
  await page.click('[data-action="launch:1"]');
  await page.fill("dialog textarea", "Keep this draft");
  assert.match(await page.innerText("#run-pool"), /Desktop locked.*Update required/);
  machine.availability = "ready";
  await refresh();
  await page.locator("#run-pool").getByText(/1\/2 ready/).waitFor();
  assert.equal(await page.inputValue("dialog textarea"), "Keep this draft");
  await page.keyboard.press("Escape");
  machine.busy = true;
  await page.click('a[href="#workflows/1"]');
  await refresh();
  await page.getByText(/No computer is ready for this workflow/).waitFor();
  await page.click("#settings-tab");
  await page.click("#edit-settings");
  await page.locator("#pool").getByText(/Busy/).waitFor();
  machine.busy = false;
  await refresh();
  await page.locator("#targetHelp").filter({hasText: /1\/2 ready/}).waitFor();
  await page.keyboard.press("Escape");
  await page.click('nav [href="#settings"]');
  await page.getByText("Server v0.2.1").waitFor();
  assert.match(await page.innerText("main"), /Office <Mac>/);
  await page.click('[data-action="agentPackages"]');
  assert.equal(await page.locator(".agent-download").count(), 4);
  await page.keyboard.press("Escape");
  data.me.role = "viewer";
  await page.reload();
  await page.getByText("System overview").waitFor();
  assert.equal(await page.locator('[data-action="agentPackages"]').count(), 0);
  await page.setViewportSize({ width: 320, height: 800 });
  assert.ok(await page.locator("body").evaluate(el => el.scrollWidth <= el.clientWidth));
  assert.deepEqual(errors, []);
  await page.close();
};
