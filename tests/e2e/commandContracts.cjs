const { assert, origin, state, mock } = require("./console.cjs");

module.exports = async function commandContracts(browser) {
  const page = await browser.newPage();
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  const data = {
    ...state,
    me: { id: 1, username: "admin", role: "admin", org_admin: true },
    users: [...state.users, { id: 2, username: "viewer", role: "viewer", enabled: true, mfa: true, sso: true }],
    runs: [{
      id: 8, actor: "requester", agent_id: 3, input: "Review", status: "awaiting_approval",
      approval: {
        requester: 7, stage: 1, fingerprint: "fixture", proposal: "Draft", apps: ["Reader"],
        rule: { mode: "continue", action: "Example", instructions: "Review",
          on_timeout: "escalate", reviewers: ["user:1"], escalators: ["user:1"], recipients: ["user:3"] },
      },
    }],
    agents: [
      { id: 3, name: "Windows", platform: "windows", enabled: true },
      { id: 4, name: "Linux", platform: "linux", enabled: false },
    ],
    workflows: [
      { id: 5, name: "Enabled", enabled: true, agent_ids: [3] },
      { id: 6, name: "Paused", enabled: false, agent_ids: [3, 4] },
    ],
  };
  const writes = [];
  await page.route("**/*", (route, req) => {
    const { pathname } = new URL(req.url());
    if (pathname === "/api/state") return route.fulfill({ json: data });
    if (req.method() !== "GET") {
      writes.push([req.method(), pathname, req.postDataJSON()]);
      const token = pathname.endsWith("/rotate") || pathname === "/api/identity/reset/2";
      return route.fulfill({ json: token ? { token: "fixture-value" } : {} });
    }
    if (pathname === "/api/identity/mfa") return route.fulfill({ json: { enabled: true, remaining: 3 } });
    return mock(route, req);
  });
  await page.goto(origin + "/#users");
  await page.locator("nav").first().waitFor();
  const action = (name, id) => page.evaluate(async ([name, id]) => {
    await (await import("/actions.js")).action(name, id);
  }, [name, id]);
  const dialog = page.locator("dialog");
  const submit = async () => {
    await dialog.locator("[type=submit]").click();
    await dialog.locator("form").waitFor({ state: "detached" });
    return writes.shift();
  };
  for (const [command, id, method, path, body] of [
    ["approve", 8, "POST", "/runs/8/review", { approve: true }],
    ["reject", 8, "POST", "/runs/8/review", { approve: false }],
    ["cancel", 8, "POST", "/runs/8/cancel", {}],
    ["switch", 3, "PATCH", "/agents/3", { enabled: false }],
    ["switch", 4, "PATCH", "/agents/4", { enabled: true }],
    ["toggle", 5, "PATCH", "/workflows/5", { enabled: false }],
    ["toggle", 6, "PATCH", "/workflows/6", { enabled: true }],
    ["deleteComputer", 3, "DELETE", "/agents/3", {}],
    ["edit", 2, "PATCH", "/users/2", { role: "viewer", enabled: true }],
  ]) {
    await action(command, id);
    if (command === "deleteComputer") assert.match(await dialog.innerText(), /workflows will pause/);
    assert.deepEqual(await submit(), [method, "/api" + path, body]);
  }

  for (const decision of ["approve", "reject", "escalate"]) {
    await action(decision + "Action", 8);
    if (decision === "reject") await dialog.locator("[name=reason]").fill("Needs correction");
    assert.deepEqual(await submit(), ["POST", "/api/runs/8/approval", {
      stage: 1, decision, fingerprint: "fixture", reason: decision === "reject" ? "Needs correction" : "",
    }]);
  }
  await assert.rejects(action("approveAction", 999), /Refresh this run/);
  const review = await page.evaluate(async () => {
    const { session } = await import("/core/state.js");
    const { approvalDetail } = await import("/features/runs/approval.js");
    const { approvalsPage } = await import("/features/runs/inbox.js");
    const run = session.state.runs[0];
    session.state.approval_keys = ["user:1"];
    session.state.rejection_notices = [{ id: 8, workflow_id: 5 }];
    const allowed = approvalDetail(run);
    const own = approvalDetail({ ...run, approval: { ...run.approval, requester: session.me.id } });
    const final = approvalDetail({ ...run, approval: { ...run.approval, stage: 2 } });
    return { allowed, own, final, inbox: approvalsPage() };
  });
  assert.match(review.allowed, /escalateAction:8/);
  assert.match(review.allowed, /approveAction:8/);
  assert.match(review.own, /approveAction:8/);
  assert.match(review.own, /You can approve your own request/);
  assert.match(review.own, /rejectAction:8/);
  assert.doesNotMatch(review.final, /escalateAction:8|approveAction:8/);
  assert.match(review.inbox, /View reason/);

  await action("user");
  await dialog.locator("[name=username]").fill("demo");
  await dialog.locator("[name=password]").fill("fixture-only-123");
  await dialog.locator("[name=default_access]").check();
  const [method, path, user] = await submit();
  assert.deepEqual([method, path, user.username, user.default_access], ["POST", "/api/users", "demo", true]);
  await action("password");
  await dialog.locator("[name=current]").fill("fixture-only-123");
  await dialog.locator("[name=password]").fill("fixture-only-456");
  assert.equal((await submit())[1], "/api/password");
  await action("mfa");
  await dialog.locator("[name=password]").fill("fixture-only-456");
  await dialog.locator("[name=code]").fill("123456");
  assert.equal((await submit())[2].action, "disable");

  for (const [command, id, path] of [["rotate", 3, "/api/agents/3/rotate"], ["resetUser", 2, "/api/identity/reset/2"]]) {
    await action(command, id);
    assert.equal((await submit())[1], path);
    assert.equal(await dialog.locator(".secret").inputValue(), "fixture-value");
    await page.evaluate(() => Object.defineProperty(navigator, "clipboard",
      { configurable: true, value: { writeText: async () => { throw new Error("Denied"); } } }));
    await action("copy");
    assert.match(await dialog.innerText(), /Use your keyboard/);
    await page.evaluate(() => { navigator.clipboard.writeText = async value => { window.copiedValue = value; }; });
    await action("copy");
    assert.equal(await page.evaluate(() => window.copiedValue), "fixture-value");
    await action("close");
    assert.equal(await dialog.locator(".secret").count(), 0);
  }
  assert.deepEqual(errors, []);
  assert.deepEqual(writes, []);
  await page.close();
};
