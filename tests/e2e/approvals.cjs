const fixture = require("./console.cjs");

module.exports = async function approvals(browser, capture, before) {
  const { assert, origin, state, mock, signIn, signOut } = before || fixture;
  const p = await browser.newPage({ viewport: { width: 1440, height: 1080 } });
  p.setDefaultTimeout(5000);
  const errors = [];
  p.on("pageerror", (e) => errors.push(e.message));
  const group = "group:" + "a".repeat(64);
  Object.assign(state, {
    users: [{ id: 1, username: "leo.park", role: "admin", enabled: true }],
    access: {},
    workspaces: [{ id: 1, name: "Finance" }],
    openai_configured: true,
    approval_directory: [
      { key: "user:1", name: "Leo Park" },
      { key: group, name: "Operations leads" },
    ],
    approval_keys: ["user:1"],
    runs: [],
    agents: [
      {
        id: 1,
        name: "FIN-02",
        platform: "windows",
        enabled: true,
        online: true,
      },
    ],
    skills: [
      {
        id: 1,
        kind: "computer",
        name: "Prepare",
        plan: {
          steps: [
            {
              name: "Verify invoice",
              instructions:
                "Read the invoice and verify the amount and beneficiary. Do not submit a payment.",
            },
          ],
          result: "",
        },
      },
    ],
    workflows: [
      {
        id: 1,
        name: "Pay supplier invoices",
        enabled: true,
        skill_id: 1,
        agent_ids: [1],
        timeout: 180,
        require_approval: true,
        app_paths: null,
      },
    ],
  });
  signIn();
  let decision;
  const events = [];
  function record(actor, action, outcome, time, details = {}) {
    events.push({
      id: events.length + 1,
      actor,
      action,
      outcome,
      details,
      target: "1",
      run_id: 1,
      created_at: "2026-12-22T10:" + time + "Z",
    });
  }
  record("maya.chen", "run.queued", "queued", "00:00");
  record("agent:1", "run.started", "started", "00:02");
  record("system", "run.approval_requested", "requested", "01:00");
  await p.route("**/*", (route, req) => {
    if (req.url().endsWith("/runs/1/events"))
      return route.fulfill({ json: events });
    if (req.url().endsWith("/runs/1/approval")) {
      decision = req.postDataJSON();
      Object.assign(run.approval, {
        approved_by: 1,
        approver: "leo.park",

      });
      Object.assign(run, {
        result: "Continued on FIN-02",
        status: "pending",
        finished_at: "2026-12-22T10:03:00Z",
      });
      state.action_requests = [];
      record("leo.park", "run.approval_approved", "approved", "03:00", {
        stage: 1,
        fingerprint,
      });
      record("system", "run.approval_consumed", "succeeded", "03:00", {

      });
      record("system", "run.pending", "pending", "03:00");
      return route.fulfill({ json: { id: 1, status: "pending" } });
    }
    return mock(route, req);
  });
  await p.goto(origin + "/#workflows/1");
  await p.locator(".node").nth(1).click();
  if (before) {
    await capture(p, "before");
    return p.close();
  }
  await p.click("#add-gate");
  await p.fill("#gate-action", "Submit transfer");
  await p.fill(
    "#gate-instructions",
    "Pay EUR 4,820.00 to Sample Ltd for invoice INV-2048, account ending 7812.",
  );
  const choose = async (field, key) => {
    const input = p.locator(
      '[data-principal="' + field + '"][value="' + key + '"]',
    );
    const summary = input.locator("..").locator("..").locator("summary");
    if (!(await input.isVisible())) await summary.click();
    await input.check();
    await summary.click();
  };
  await choose("reviewers", "user:1");
  assert.equal(await p.isChecked("#close-stop"), false);
  assert.equal(await p.isChecked("#close-wait"), false);
  await p.check("#close-stop");
  await p.check("#close-wait");
  await p.selectOption("#gate-timeout", "escalate");
  await choose("recipients", group);
  await choose("escalators", "user:1");
  await p.fill("#gate-minutes", "12");
  await p.waitForSelector(".route:text('No decision after 12 minutes')");
  await p.fill("#gate-minutes", "14");
  await p.click("#save-workflow");
  await p.waitForSelector("#toast:text('Workflow saved')");
  await p.reload();
  await p.click('[data-path="gate"]');
  assert.equal(await p.inputValue("#gate-action"), "Submit transfer");
  assert.ok(await p.isChecked("#close-stop"));
  assert.ok(await p.isChecked("#close-wait"));
  assert.equal(await p.locator(".gate-flow [data-focus^=close-]").count(), 2);
  assert.match(await p.locator(".lane.wait").innerText(), /After final timeout/);
  const width = async (selector) =>
    (await p.locator(selector).boundingBox()).width;
  const ratio = (await width(".canvas")) / (await width(".editor .panel"));
  assert.ok(ratio > 1.95 && ratio < 2.05);
  if (capture) await capture(p, "after");
  await p.click("#settings-tab");
  await p.click("#step-tab");
  await p.waitForSelector("#gate-action");
  await p.click(".route.wait, .wait .route");
  await p.waitForSelector("#gate-wait.focus");
  await p.setViewportSize({ width: 390, height: 850 });
  assert.ok(
    await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  );
  await p.setViewportSize({ width: 1440, height: 1080 });
  const fingerprint = "b3ce095c".repeat(8);
  const rule = state.workflows[0].approval;
  assert.deepEqual(rule.recipients, [group]);
  const run = {
    id: 1,
    workflow_id: 1,
    agent_id: 1,
    actor: "maya.chen",
    source: "manual",
    created_at: "2026-12-22T10:00:00Z",
    started_at: "2026-12-22T10:00:02Z",
    input: "Verify invoice INV-2048 for Sample Ltd.",
    status: "awaiting_approval",
    approval_until: "2026-12-22T10:15:00Z",
    action: rule.action,
    approval: {
      rule,
      stage: 1,
      fingerprint,
      requester: 2,
      model: state.model,
      platform: "windows",
      mode: "managed",
      apps: ["Invoice Viewer"],
      proposal:
        "Invoice INV-2048 matches purchase order PO-391. EUR 4,820.00 due to Sample Ltd, account ending 7812.",
    },
  };
  state.runs = state.action_requests = [run];
  await p.goto(origin + "/#approvals");
  await p.reload();
  await p.waitForSelector(".action-requests a");
  if (capture) await capture(p, "inbox");
  await p.click(".action-requests a");
  await p.waitForSelector('[data-action="approveAction:1"]');
  if (capture) await capture(p, "request");
  await p.click('[data-action="approveAction:1"]');
  await p.click("dialog [type=submit]");
  await p.waitForSelector("#toast:text('Decision recorded')");
  assert.deepEqual(decision, {
    decision: "approve",
    fingerprint,
    stage: 1,
    reason: "",
  });
  await p.reload();
  await p.waitForSelector("[data-event='4']");
  await p.waitForSelector("text=Continued on FIN-02");
  assert.equal(await p.locator('[data-action="approveAction:1"]').count(), 0);
  if (capture) await capture(p, "audit");
  assert.deepEqual(errors, []);
  await p.close();
  signOut();
};
