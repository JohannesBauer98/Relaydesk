const { assert, origin, state, mock } = require("./console.cjs");

module.exports = async function approvalInbox(browser) {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  const group = "group:" + "a".repeat(64);
  const team = { key: group, name: "Team <Review>", available: false };
  const rule = {
    action: "Read the second title", instructions: "Check the tab title.", mode: "continue",
    reviewers: [group], recipients: [], escalators: [], minutes: 30, on_timeout: "stop",
  };
  const flow = { id: 7, name: "Firefox test", enabled: true, skill_id: 1, agent_ids: [1], approval: rule };
  const request = {
    id: 60, workflow_id: 7, actor: "admin", stage: 1, action: rule.action,
    reviewers: rule.reviewers, approval_until: "2026-12-26T17:55:59Z",
  };
  const run = {
    ...request, status: "awaiting_approval", agent_id: 1, input: "TEST-01", source: "manual",
    approval: { requester: 1, stage: 1, rule, proposal: "Example <Domain>", apps: [] },
  };
  const data = {
    ...state, me: { id: 1, username: "admin", role: "admin" }, openai_configured: true,
    approval_directory: [team], approval_keys: ["user:1"], workflows: [flow], runs: [run],
    action_requests: [], my_requests: [request], pending: [], rejection_notices: [],
    agents: [{ id: 1, name: "VM", platform: "linux", enabled: true, online: true }],
    skills: [{ id: 1, name: "Read", kind: "computer",
      plan: { steps: [{ name: "Read", instructions: "Read the title" }], result: "" } }],
  };
  await page.route("**/*", (route, req) => {
    const path = new URL(req.url()).pathname;
    if (path === "/api/state") return route.fulfill({ json: data });
    if (path === "/api/runs/60/events") return route.fulfill({ json: [] });
    return mock(route, req);
  });
  const refresh = () => page.evaluate(() => window.dispatchEvent(new Event("relaydesk:refresh")));
  const fits = async () => assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.goto(origin + "/#approvals");
  await page.locator('[href="#approvals/mine"][aria-current]').waitFor();
  await page.getByText("No active reviewer", { exact: true }).waitFor();
  await fits();
  await page.click('[href="#approvals/review"]');
  await page.getByText("Nothing for you to review").waitFor();
  await page.click('[href="#approvals/mine"]');
  await page.click('.action-requests [href="#runs/60"]');
  await page.getByText("No active reviewer at this stage").waitFor();
  assert.equal(await page.locator('[data-action="approveAction:60"]').count(), 0);
  await page.getByText("Example <Domain>", { exact: true }).waitFor();
  await fits();
  await page.goto(origin + "/#workflows");
  await page.click('[data-action="launch:7"]');
  await page.getByText("No eligible reviewer", { exact: true }).waitFor();
  const start = page.locator("dialog [type=submit]");
  assert.ok(await start.isDisabled());
  await page.click('dialog [href="#workflows/7/approval"]');
  await page.locator('[data-principal="reviewers"]').waitFor();
  await page.click('[data-action="launch:7"]');
  await page.fill("dialog textarea", "Keep this input");
  team.available = true;
  await refresh();
  await page.locator("dialog").getByText("Approval required").waitFor();
  assert.ok(await start.isEnabled());
  assert.equal(await page.inputValue("dialog textarea"), "Keep this input");
  await page.keyboard.press("Escape");
  await page.goto(origin + "/#runs/60");
  await page.getByText("Waiting for Team <Review>").waitFor();
  assert.equal(await page.locator('[data-action="rejectAction:60"]').count(), 0);
  data.approval_keys.push(group);
  data.action_requests = [request];
  await refresh();
  await page.getByText("You can approve your own request").waitFor();
  await fits();
  await page.click('[data-action="approveAction:60"]');
  await page.getByRole("button", { name: "Confirm approval" }).waitFor();
  await page.keyboard.press("Escape");
  await page.goto(origin + "/#approvals");
  await page.locator('[href="#approvals/review"][aria-current]').waitFor();
  await page.getByText("Your decision").waitFor();
  await fits();
  assert.deepEqual(errors, []);
  await page.close();
};
