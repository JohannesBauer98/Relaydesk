const { assert, origin, state, mock } = require("./console.cjs");

module.exports = async function draftValidation(browser) {
  const page = await browser.newPage();
  page.setDefaultTimeout(5000);
  const step = { name: "Read", instructions: "Header\n---\nBody" };
  const flow = { id: 1, skill_id: 1, name: "Report", agent_ids: [1], version: 1,
    timeout: 60, enabled: true };
  const data = { ...state, me: { username: "test", role: "admin" }, model: "",
    workflows: [flow], approval_directory: [{ key: "user:2", name: "Reviewer" }], openai_configured: true,
    agents: [{ id: 1, platform: "linux", name: "Lab", enabled: true, online: true }],
    skills: [{ id: 1, kind: "computer", plan: { steps: [step, { name: "Send", instructions: "Send it" }] } }] };
  const writes = [];
  await page.route("**/*", (route, req) => {
    if (req.method() !== "GET") {
      writes.push(req.method());
      return route.fulfill({ status: 409, json: { detail: "Unexpected submission" } });
    }
    if (new URL(req.url()).pathname === "/api/state") return route.fulfill({ json: data });
    return mock(route, req);
  });
  await page.goto(origin + "/#workflows/1");
  const saveError = async text => {
    await page.click("#save-workflow");
    await page.locator("#toast").filter({ hasText: text }).waitFor();
  };
  await page.click("#edit-text");
  const text = page.locator("dialog textarea[name=text]");
  assert.equal(await text.inputValue(), step.instructions + "\n----\nSend it");
  await text.fill("Missing divider");
  await page.click("dialog [type=submit]");
  await page.getByText(/Keep one non-empty block/).waitFor();
  await page.keyboard.press("Escape");
  const nodes = page.locator(".canvas > .node");
  await nodes.nth(1).click();
  assert.equal(await page.inputValue("#instructions"), step.instructions);
  await nodes.nth(1).evaluate(node => {
    const dataTransfer = new DataTransfer();
    for (const type of ["dragstart", "dragover", "dragleave", "drop"])
      node.dispatchEvent(new DragEvent(type, { dataTransfer, cancelable: true }));
  });
  assert.equal(await page.locator(".node.drop").count(), 0);
  assert.equal(await page.locator("#discard").isVisible(), false);
  await page.fill("#step-name", "");
  assert.equal(await nodes.nth(1).locator("strong").innerText(), "Untitled step");
  page.once("dialog", dialog => dialog.dismiss());
  await page.click('nav a[href="#agents"]');
  await page.waitForURL(origin + "/#workflows/1");
  assert.equal(await page.inputValue("#step-name"), "");
  await page.click("#settings-tab");
  assert.match(await nodes.nth(1).innerText(), /Untitled step/);
  await page.click("#discard");
  await nodes.last().click();
  await page.fill("#result", "a".repeat(4000));
  await saveError("Limit all instructions");
  await page.click("#discard");
  await page.click("#settings-tab");
  await page.fill("#settings-name", "   ");
  await saveError("Enter a workflow name");
  assert.equal(await page.evaluate(() => document.activeElement.id), "settings-name");
  await page.click("#discard");
  await page.click("#add-gate");
  await page.click(".gate-panel details summary");
  const reviewer = page.locator('[data-principal="reviewers"]');
  await reviewer.check();
  await reviewer.uncheck();
  await page.locator(".gate-panel details summary").getByText("Select people or groups").waitFor();
  await page.dispatchEvent(".gate-panel", "input");
  await page.selectOption("#gate-reject", "no");
  await saveError("Enter the proposed action");
  await page.click('[data-path="completion"]');
  await page.locator("#result").waitFor();
  await page.click('[data-path="gate"]');
  page.once("dialog", dialog => dialog.dismiss());
  await page.click("#delete-gate");
  assert.equal(await page.locator(".gate-flow").count(), 1);
  page.once("dialog", dialog => dialog.accept());
  await page.click("#delete-gate");
  assert.equal(await page.locator(".gate-flow").count(), 0);

  const refresh = () => page.evaluate(async () => (await import("/sync.js")).sync(true));
  flow.version++;
  await refresh();
  await page.getByText(/This workflow changed elsewhere/).waitFor();
  await saveError("Workflow changed elsewhere");
  await page.click("#discard");
  data.skills[0].plan.steps = Array.from({ length: 100 }, (_, i) => ({ name: "Step " + i, instructions: "Read" }));
  flow.version++;
  await refresh();
  await nodes.nth(1).click();
  await page.click("#remove");
  await page.click('[data-insert="1"]');
  await page.click("#undo");
  await page.getByText("A workflow can have up to 100 actions.").waitFor();
  assert.equal(await nodes.count(), 102);
  await page.click("#discard");
  data.skills[0].plan.steps = [step];
  data.skills[0].kind = "retired";
  flow.version++;
  await refresh();
  await page.getByText(/Retired instructions/).waitFor();
  assert.equal(await page.locator("#save-workflow").count(), 0);
  await page.click("#settings-tab");
  await page.getByText("Manage computers").waitFor();
  await nodes.last().click();
  await page.getByText("No result format specified.").waitFor();
  assert.deepEqual(writes, []);
  await page.close();
};
