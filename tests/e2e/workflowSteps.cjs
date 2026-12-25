const { assert, origin, state, mock, signIn, signOut, unsafe } = require("./console.cjs");

module.exports = async function workflowSteps(browser) {
  signIn();
  const p = await browser.newPage();
  p.setDefaultTimeout(5000);
  const errors = [];
  p.on("pageerror", e => errors.push(e.message));
  const original = "Read the report.\n\nKeep this paragraph intact.";
  Object.assign(state, {
    agents: [{ id: 1, name: "Test Mac", platform: "macos", enabled: true, online: true }],
    skills: [{ id: 1, kind: "computer", name: "Read", instructions: original }],
    workflows: [{ id: 1, name: "Reports", enabled: true, skill_id: 1, agent_ids: [1],
      timeout: 60, require_approval: false, app_paths: null }],
  });
  let reject = true;
  await p.route("**/*", (route, req) => {
    if (reject && req.method() === "PUT") {
      reject = false;
      return route.fulfill({ status: 409, json: { detail: "Wait for queued jobs" } });
    }
    return mock(route, req);
  });
  await p.goto(origin + "/#workflows/1");
  const nodes = p.locator(".node");
  await nodes.nth(1).click();
  assert.equal(await p.inputValue("#instructions"), original);
  assert.ok(await p.isDisabled("#remove"));
  await p.fill("#instructions", "Discard this");
  await p.click("#discard");
  assert.equal(await p.inputValue("#instructions"), original);
  await p.click('[data-insert="1"]');
  await p.fill("#step-name", unsafe);
  await p.fill("#instructions", "Close the window");
  await p.click("#up");
  assert.equal(await nodes.nth(1).locator("strong").innerText(), unsafe);
  await p.click("#down");
  await nodes.nth(2).dragTo(nodes.nth(1));
  assert.equal(await nodes.nth(1).locator("strong").innerText(), unsafe);
  await p.click("#remove");
  assert.equal(await nodes.count(), 3);
  await p.click("#undo");
  await p.click("#down");
  await p.click("#edit-text");
  assert.equal(await p.inputValue("[name=text]"), original + "\n---\nClose the window");
  await p.fill("[name=result]", "Return the title");
  await p.click("dialog [type=submit]");
  await p.click("#settings-tab");
  assert.equal(await p.locator("#edit-settings").count(), 0);
  assert.equal(await p.inputValue("#max-steps"), "30");
  assert.equal(await p.inputValue("#loop-detection"), "3");
  await p.fill("#duration", "29");
  await p.click("#save-workflow");
  await p.waitForSelector("#toast:text('Timeout must be between')");
  await p.fill("#duration", "150");
  await p.uncheck("#pool [name=agent]");
  await p.click("#save-workflow");
  await p.waitForSelector("#toast:text('Select at least one enabled computer')");
  await p.check("#pool [name=agent]");
  await p.check('[name="require_approval"]');
  await p.uncheck('[name="require_approval"]');
  assert.equal(reject, true, "Invalid drafts must not submit changes");
  await p.fill("#max-steps", "201");
  await p.click("#save-workflow");
  await p.waitForSelector("#toast:text('Max steps per run')");
  await p.fill("#max-steps", "60");
  await p.fill("#loop-detection", "");
  await p.click("#save-workflow");
  await p.waitForSelector("#toast:text('Loop detection')");
  await p.fill("#loop-detection", "0");
  await nodes.last().click();
  await p.check("#review");
  await p.click("#save-workflow");
  await p.waitForSelector("#toast:text('Wait for queued jobs')");
  assert.equal(await p.inputValue("#result"), "Return the title");
  await p.click("#save-workflow");
  await p.waitForSelector("#toast:text('Workflow saved')");
  await p.reload();
  await nodes.nth(2).click();
  assert.equal(await p.inputValue("#instructions"), "Close the window");
  assert.equal(await p.locator("main script").count(), 0);
  assert.equal(state.workflows[0].timeout, 150);
  assert.equal(state.workflows[0].max_steps, 60);
  assert.equal(state.workflows[0].loop_detection, 0);
  assert.ok(state.workflows[0].require_approval);
  await p.setViewportSize({width: 375, height: 812});
  assert.equal(await p.evaluate(() => document.body.scrollWidth), 375);
  assert.deepEqual(errors, []);
  await p.close();
  signOut();
  Object.assign(state, { agents: [], workflows: [], skills: [] });
};
