const { assert, origin, state, mock } = require("./console.cjs");

module.exports = async function triggerBoundaries(browser) {
  const page = await browser.newPage();
  page.setDefaultTimeout(5000);
  const flow = { id: 8, name: "Sample", enabled: true, agent_ids: [],
    schedule: { cron: "15 9 * * *" } };
  const data = { ...state, me: { username: "test", role: "admin" }, workflows: [flow],
    mailboxes: state.mailboxes.slice(0, 1) };
  const writes = [];
  await page.route("**/*", (route, req) => {
    const { pathname } = new URL(req.url());
    if (pathname === "/api/state") return route.fulfill({ json: data });
    if (pathname === "/api/workflows/8/webhook") {
      writes.push(req.postDataJSON());
      return route.fulfill({ json: writes.length === 1 ? { secret: "sample-only" } : {} });
    }
    if (pathname === "/api/workflows/8/run")
      return route.fulfill({ status: 409, json: { detail: "Workflow paused" } });
    return mock(route, req);
  });
  await page.goto(origin + "/#workflows");
  await page.getByText("Sample", { exact: true }).waitFor();
  await page.fill("#flow-search", "Samp");
  flow.email = { mailbox: "finance" };
  await page.evaluate(async () => (await import("/sync.js")).sync(true));
  assert.equal(await page.evaluate(() => document.activeElement.id), "flow-search");
  assert.equal(await page.inputValue("#flow-search"), "Samp");
  await page.getByText("finance@example.org", { exact: true }).waitFor();
  delete flow.email;
  await page.evaluate(async () => (await import("/sync.js")).sync(true));
  const open = action => page.evaluate(async action => {
    const { workflowsActions } = await import("/features/workflows/actions.js");
    workflowsActions[action](8);
  }, action);
  const submit = () => page.click('dialog [type=submit]');
  const close = () => page.keyboard.press("Escape");
  const field = name => page.locator('dialog [name="' + name + '"]');
  await page.evaluate(async () => {
    const { workflowsActions } = await import("/features/workflows/actions.js");
    const { supportedValuesOf, DateTimeFormat } = Intl;
    try {
      Intl.supportedValuesOf = undefined;
      Intl.DateTimeFormat = () => ({ resolvedOptions: () => ({}) });
      workflowsActions.schedule(8);
    } finally { Object.assign(Intl, { supportedValuesOf, DateTimeFormat }); }
  });
  assert.equal(await field("timezone").inputValue(), "UTC");
  assert.equal(await field("preset").inputValue(), "custom");
  await field("cron").fill("0 9 * * *");
  assert.equal(await field("preset").inputValue(), "0 9 * * *");
  await field("preset").selectOption("custom");
  assert.equal(await page.evaluate(() => document.activeElement.name), "cron");
  await field("input").fill(" ");
  await submit();
  await page.getByText("Provide an input for each scheduled run.").waitFor();
  await close();

  await open("email");
  assert.equal(await field("mailbox").inputValue(), "private");
  await field("mailbox").selectOption("finance");
  await field("sender").fill("demo@example.org");
  await field("input").fill(" ");
  await submit();
  await page.getByText("Provide a fixed input for matching emails.").waitFor();
  await close();
  await open("rotatehook");
  await submit();
  assert.equal(await page.inputValue("dialog .secret"), "sample-only");
  await close();
  await open("hookoff");
  await submit();
  await page.getByText("Webhook disabled").waitFor();
  assert.deepEqual(writes, [{ enabled: true }, { enabled: false }]);

  await open("launch");
  await page.getByText("OpenAI key required").waitFor();
  await close();
  const refresh = () => page.evaluate(async () => (await import("/sync.js")).sync(true));
  data.openai_configured = true;
  await refresh();
  await open("launch");
  await field("input").fill("example");
  await submit();
  await page.getByText("Workflow paused").waitFor();
  data.workflows = [];
  await refresh();
  await page.getByText("Workflow no longer available.").waitFor();
  await page.close();
};
