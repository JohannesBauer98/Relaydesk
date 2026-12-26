const { assert, origin, state, mock, signIn, signOut } = require("./console.cjs");

module.exports = async function workflowCreation(browser) {
  const p = await browser.newPage();
  p.setDefaultTimeout(5000);
  const errors = [];
  p.on("pageerror", e => errors.push(e.message));
  signIn();
  let attempts = 0;
  await p.route("**/*", (route, req) => {
    if (req.url().endsWith("/api/workflows"))
      assert.ok(!req.postData().includes("draft-only-secret"));
    if (req.url().endsWith("/api/workflows") && ++attempts === 1)
      return route.fulfill({ status: 409, json: { detail: "Name already taken" } });
    if (req.url().endsWith("/1/email")) {
      assert.equal(req.postDataJSON().connection.secret, "draft-only-secret");
      return route.fulfill({ status: 422, json: { detail: "Mailbox unavailable" } });
    }
    return mock(route, req);
  });
  const start = () => p.click('[data-action="flow"]');
  await p.goto(origin + "/#workflows");
  await start();
  await p.getByText("Register an enabled computer first.").waitFor();
  state.agents = [{ id: 1, name: "Mac", platform: "macos", enabled: true, online: true,
    poll_mode: "managed", approved_apps: ["/Applications/Safari.app"] }];
  await p.reload();
  await start();
  await p.waitForSelector("#workflow-name");
  assert.equal(await p.innerText("#access-label"), "Safari only");
  await p.fill("#workflow-name", "Temporary");
  p.once("dialog", dialog => dialog.accept());
  await p.click("#cancel-workflow");
  await start();
  assert.equal(await p.inputValue("#workflow-name"), "");
  await p.click("#save-workflow");
  await p.getByText("Enter a workflow name.").waitFor();
  assert.ok(await p.locator("#workflow-name").evaluate(input => input === document.activeElement));
  await p.fill("#workflow-name", "Reports");
  await p.fill("#step-name", "Read");
  await p.fill("#instructions", "Read the title.");
  await p.click('[data-insert="1"]');
  await p.click("#save-workflow");
  await p.getByText("Enter a name and instructions for this step.").waitFor();
  await p.fill("#step-name", "Summarize");
  await p.fill("#instructions", "Return the title.");
  await p.locator(".node").first().click();
  await p.click('[data-trigger="schedule"]');
  await p.fill("[name=input]", "Daily report");
  await p.click("dialog [type=submit]");
  await p.click('[data-trigger="email"]');
  await p.fill("[name=label]", "Reports inbox");
  await p.fill("[name=graph_mailbox]", "reports@example.org");
  await p.fill("[name=graph_tenant_id]", "11111111-1111-1111-1111-111111111111");
  await p.fill("[name=graph_client_id]", "22222222-2222-2222-2222-222222222222");
  await p.fill("[name=secret]", "draft-only-secret");
  await p.fill("[name=sender]", "reports@example.org");
  await p.fill("[name=input]", "Email report");
  await p.click("dialog [type=submit]");
  await p.click('[data-trigger="webhook"]');
  assert.equal(attempts, 0);
  await p.click("#save-workflow");
  await p.waitForSelector("#toast:text('Name already taken')");
  assert.equal(await p.inputValue("#workflow-name"), "Reports");
  await p.fill("#workflow-name", "Daily reports");
  await p.click("#save-workflow");
  await p.waitForSelector("dialog .secret");
  assert.equal(await p.inputValue(".secret"), "webhook-secret");
  assert.match(await p.innerText("dialog"), /Mailbox unavailable/);
  assert.equal(state.workflows.length, 1);
  assert.equal(state.workflows[0].schedule.input, "Daily report");
  assert.equal(state.skills[0].plan.steps.length, 2);
  assert.equal(attempts, 2);
  state.users[0].role = "operator";
  await p.goto(origin + "/#workflows/new");
  await p.reload();
  await p.waitForSelector(".flow-table");
  assert.equal(await p.locator("#workflow-name").count(), 0);
  state.users[0].role = "admin";
  assert.deepEqual(errors, []);
  await p.close();
  signOut();
  Object.assign(state, { agents: [], workflows: [], skills: [] });
};
