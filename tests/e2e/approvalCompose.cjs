/** Run only against the isolated Compose project. No inference or desktop calls. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require(process.env.PLAYWRIGHT_CORE || "playwright-core");
const { TEST_PROJECT, TEST_URL, RELAYDESK_CONFIG } = process.env;
assert.match(TEST_PROJECT || "", /^relaydesk-test-\d+$/);
assert.match(TEST_URL || "", /^http:\/\/127\.0\.0\.1:\d+$/);

async function test(browser) {
  const page = await browser.newPage();
  page.setDefaultTimeout(10000);
  const password = fs
    .readFileSync(path.join(RELAYDESK_CONFIG, "app.env"), "utf8")
    .split("BOOTSTRAP_PASSWORD=")[1]
    .trim();
  const post = async (client, endpoint, data, bearer) => {
    const response = await client.post(TEST_URL + "/api/" + endpoint, {
      data,
      headers: bearer
        ? { Authorization: "Bearer " + bearer }
        : { "X-Relaydesk": "1" },
    });
    assert.ok(
      response.ok(),
      endpoint + " failed with HTTP " + response.status(),
    );
    return response.json();
  };
  await page.goto(TEST_URL);
  await page.fill("[name=username]", "admin");
  await page.fill("[name=password]", password);
  await page.click(".login button");
  await page.waitForSelector('nav [href="#workflows"]');
  const admin = page.request;
  const worker = await post(admin, "agents", {
    name: "Approval computer",
    platform: "linux",
  });
  const username = "payment.operator";
  await post(admin, "users", { username, password, role: "operator" });
  const operator = (await browser.newContext()).request;
  await post(operator, "login", { username, password });
  const flow = await post(admin, "workflows", {
    name: "Check invoice",
    agent_ids: [worker.id],
    timeout: 180,
    require_approval: true,
    plan: {
      steps: [{ name: "Verify invoice", instructions: "Read only." }],
      result: "",
    },
  });
  await page.goto(TEST_URL + "/#workflows/" + flow.id);
  await page.reload();
  await page.click("#add-gate");
  await page.fill("#gate-action", "Submit transfer");
  await page.fill("#gate-instructions", "EUR 4,820.00 to Sample Ltd, INV-2048");
  if (!(await page.isVisible('[data-principal="reviewers"][value="user:1"]')))
    await page.click(".gate-panel summary");
  await page.check('[data-principal="reviewers"][value="user:1"]');
  await page.click("#save-workflow");
  await page.waitForSelector("#toast:text('Workflow saved')");
  const state = await (await operator.get(TEST_URL + "/api/state")).json();
  const preview = state.workflows.find(f => f.id === flow.id).approval_preview;
  assert.deepEqual(state.approval_directory, []);
  assert.deepEqual(preview.contacts, [{ key: "user:1", name: "admin", available: true }]);
  assert.ok(!("instructions" in preview));
  const run = await post(operator, "workflows/" + flow.id + "/run", {
    input: "Verify INV-2048",
  });
  const claim = () =>
    post(admin, "agent/claim", { platform: "linux" }, worker.token);
  const { job } = await claim();
  assert.equal(job.id, run.id);
  assert.equal(job.instructions, "Read only.");
  await post(
    admin,
    "agent/finish",
    { id: run.id, lease: job.lease, result: "Verified", error: "" },
    worker.token,
  );
  assert.equal((await claim()).job, null);
  await page.goto(TEST_URL + "/#approvals");
  await page.reload();
  await page.click('.action-requests a[href="#runs/' + run.id + '"]');
  await page.click('[data-action="approveAction:' + run.id + '"]');
  await page.click("dialog [type=submit]");
  await page.waitForSelector("text=Simulation receipt");
  const read = async (suffix) =>
    (await admin.get(TEST_URL + "/api/runs/" + run.id + suffix)).json();
  assert.equal((await read("")).status, "pending");
  assert.equal((await read("")).approval.receipt, "SIM-" + run.id);
  const actions = (await read("/events")).map((e) => e.action);
  for (const name of ["requested", "approved", "consumed"])
    assert.equal(actions.filter((a) => a === "run.approval_" + name).length, 1);
  assert.equal((await claim()).job, null);

  // The same person can create the workflow, start the run and review the action.
  await page.goto(TEST_URL + "/#workflows/" + flow.id);
  await page.click('[data-action="launch:' + flow.id + '"]');
  await page.getByText("You can approve this run", { exact: true }).waitFor();
  await page.fill("dialog textarea", "Verify INV-2049");
  await page.click("dialog [type=submit]");
  await page.waitForURL(/#runs\/\d+$/);
  const own = (await claim()).job;
  assert.ok(page.url().endsWith("#runs/" + own.id));
  await post(admin, "agent/finish",
    { id: own.id, lease: own.lease, result: "Verified INV-2049", error: "" },
    worker.token);
  await page.goto(TEST_URL + "/#approvals");
  await page.reload();
  const entry = page.locator('.action-requests a[href="#runs/' + own.id + '"]');
  await page.locator('[href="#approvals/review"][aria-current]').waitFor();
  await entry.filter({ hasText: "Review action" }).waitFor();
  await page.click('[href="#approvals/mine"]');
  await entry.filter({ hasText: "View run" }).click();
  await page.getByText("You can approve your own request").waitFor();
  await page.click('[data-action="approveAction:' + own.id + '"]');
  await page.locator("dialog").getByText("Verified INV-2049").waitFor();
  await page.click("dialog [type=submit]");
  await page.getByText("Simulation receipt SIM-" + own.id, { exact: true }).waitFor();
  assert.equal((await claim()).job, null);
  await page.goto(TEST_URL + "/#approvals/results");
  await entry.waitFor();
  console.log(
    "Approval editor, separate operator, self-approval, inbox, receipt and audit passed.",
  );
}

(async () => {
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  try {
    await test(browser);
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
