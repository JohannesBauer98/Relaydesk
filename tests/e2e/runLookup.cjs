const { assert, origin, state, mock, unsafe } = require("./console.cjs");

module.exports = async function runLookup(browser) {
  const page = await browser.newPage();
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  const summary = { id: 42, workflow_id: 1, workflow_version: 2, status: "succeeded" };
  const data = { ...state, revision: "v1", me: { username: "demo", role: "admin" } };
  let run = { ...summary, input: "Private input", result: "Private result", status: "pending" };
  const event = {
    id: 1, run_id: 42, action: "run.succeeded", outcome: "succeeded",
    created_at: "2026-02-01T10:00:00Z", details: {},
  };
  await page.route("**/*", (route, req) => {
    switch (new URL(req.url()).pathname) {
      case "/api/state": return route.fulfill({ json: data });
      case "/api/runs": return route.fulfill({ json: { rows: [], total: 0 } });
      case "/api/runs/99": return route.fulfill({ status: 404, json: { detail: "Unknown run" } });
      case "/api/runs/42": return route.fulfill({ json: run });
      case "/api/runs/42/events": return route.fulfill({ json: [event] });
      default: return mock(route, req);
    }
  });
  await page.goto(origin + "/#runs");
  await page.click('[data-action="lookup"]');
  const lookup = async key => {
    await page.fill('dialog [name="key"]', key);
    await page.getByRole("button", { name: "Open run" }).click();
  };
  await lookup("99");
  await page.getByText("Unknown run").waitFor();
  await lookup("42");
  await page.getByText("Private result").waitFor();
  assert.equal(await page.locator("dialog[open]").count(), 0);
  assert.equal(await page.locator('[data-action="approve:42"], [data-action="reject:42"]').count(), 2);

  const refresh = () => page.evaluate(async () => (await import("/sync.js")).sync(true));
  run = { ...run, result: "", status: "uncertain", error: unsafe };
  await refresh();
  await page.getByText(unsafe).waitFor();
  await page.getByText(/Check the target system/).waitFor();
  assert.equal(await page.locator("main script").count(), 0);

  run = { ...run, status: "queued", error: "" };
  await refresh();
  await page.click('[data-action="cancel:42"]');
  await page.locator("dialog[open]").waitFor();
  // Losing content access must also invalidate the cached run and pending modal.
  data.me = { username: "demo", role: "viewer" };
  data.runs = [summary];
  run = summary;
  await refresh();
  await page.getByText("Inputs and results require content access.").waitFor();
  await page.locator("#history").getByText("run.succeeded").waitFor();
  assert.equal(await page.locator('dialog[open], #run-cost, #offline:visible, [href="#audit/42"]').count(), 0);
  assert.doesNotMatch(await page.locator("main").innerText(), /Private|Cancel run/);
  assert.deepEqual(errors, []);
  await page.close();
};
