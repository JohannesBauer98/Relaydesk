const { assert, origin, state, mock, unsafe } = require("./console.cjs");

module.exports = async function runFailure(browser) {
  const page = await browser.newPage({ viewport: { width: 1360, height: 900 }, timezoneId: "UTC" });
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  const run = {
    id: 42, workflow_id: 7, workflow_version: 1, agent_id: 2, status: "failed",
    actor: "demo", source: "manual", input: "Read the sample page heading.",
    error: "The model couldn’t see the required heading. Review the target app.",
    created_at: "2026-02-01T10:00:00Z", started_at: "2026-02-01T10:00:01Z",
    finished_at: "2026-02-01T10:00:17Z",
  };
  const flow = { id: 7, skill_id: 8, version: 1, name: "Firefox approval test", enabled: true, approval: {} };
  const data = {
    ...state, me: { username: "demo", role: "admin" }, runs: [run],
    workflows: [flow], agents: [{ id: 2, name: "Debian test VM" }],
    skills: [{ id: 8, plan: { steps: [{ name: "Read the sample page heading in Firefox ESR" }] } }],
  };
  const events = [];
  const add = (action, second, details = {}, request_id = null) => events.push({
    id: events.length + 1, run_id: 42, actor: "system", action, request_id,
    created_at: "2026-02-01T10:00:" + String(second).padStart(2, "0") + "Z",
    outcome: action.endsWith("failed") ? "failed" : action.split(".").at(-1), details,
  });
  add("run.queued", 0);
  add("run.started", 1);
  const failure_code = "HEADING_NOT_VISIBLE";
  ["screenshot", "click", "keypress", "type", "keypress", null].forEach((kind, i) => {
    const step = i + 1, second = [3, 5, 7, 10, 14, 17][i], request = "sample-" + step;
    const info = {
      step, model: "gpt-6.2-sol", http_status: 200, duration_ms: 1600,
      total_tokens: 2100, estimated_cost_usd: { input: 0.004, output: 0.001 },
    };
    add("openai.requested", second - 2, { step }, request);
    if (!kind) {
      add("openai.failed", second, { ...info, failure_code }, request);
      add("run.model_failed", second, { step, failure_code, phase: "preparation" }, request);
      return;
    }
    add("openai.completed", second, { ...info, actions: [kind] }, request);
    add("run.step", second, { step, actions: [kind] });
    add("action.started", second, { step, index: 1, kind });
    add("action.completed", second, { step, index: 1, kind });
  });
  run.last_event_id = events.at(-1).id;
  let unavailable = false;
  await page.route("**/*", (route, req) => {
    const path = new URL(req.url()).pathname;
    if (path === "/api/state") return route.fulfill({ json: data });
    if (path === "/api/runs/42/events")
      return route.fulfill(unavailable ? { status: 503, json: { detail: "No events" } } : { json: events });
    return mock(route, req);
  });
  await page.goto(origin + "/#runs/42");
  await page.waitForSelector("#history [data-event]");
  if (process.env.RELAYDESK_FAILURE_IMAGE)
    await page.screenshot({path: process.env.RELAYDESK_FAILURE_IMAGE});

  const card = page.locator("#run-failure");
  const timeline = page.locator("#run-steps");
  assert.match(await card.innerText(), /Preparation · Computer use · Step 6.*Page heading not visible.*Approval was never requested/s);
  assert.match(await card.innerText(), /Read the sample page heading in Firefox ESR/);
  assert.equal(await timeline.locator(".receipt:visible").count(), 3);
  assert.match(await timeline.innerText(), /Step 5.*Keypress completed.*Last confirmed action.*Step 6/s);
  await timeline.locator("summary").press("Enter");
  assert.equal(await timeline.locator(".receipt:visible").count(), 6);
  assert.match(await timeline.innerText(), /Screenshot requested/);
  await card.locator("summary").click();
  assert.match(await card.innerText(), /HTTP 200 confirms.*HEADING_NOT_VISIBLE.*sample-6/s);
  if (process.env.RELAYDESK_FAILURE_DETAILS_IMAGE)
    await page.screenshot({path: process.env.RELAYDESK_FAILURE_DETAILS_IMAGE});
  await page.click("[data-action=onlyAI]");
  assert.ok(await card.locator("details").getAttribute("open") !== null);
  assert.equal(await timeline.locator(".receipt:visible").count(), 6);

  // Unknown codes still show the stored, escaped reason and never become HTML.
  events.at(-1).details.failure_code = unsafe;
  run.error = "A newer server stopped the run.";
  await page.reload();
  await card.getByText("Model decision failed").waitFor();
  await card.locator("summary").click();
  await card.getByText(unsafe).waitFor();
  assert.equal(await card.locator("script").count(), 0);

  // A local step budget failure must not mark the last confirmed action as failed.
  const finalStep = events.splice(-3);
  add("run.failed", 17, { step: 5, failure_code: "STEP_LIMIT_REACHED", phase: "execution" });
  run.error = "Workflow step limit reached.";
  await page.reload();
  await card.getByText("Workflow step limit reached", { exact: true }).waitFor();
  assert.match(await card.innerText(), /After step 5/);
  assert.doesNotMatch(await timeline.innerText(), /Failed/);
  events.pop();
  events.push(...finalStep);

  // Older failures have no model text. Never infer a blocker from an unrelated trace.
  events.at(-1).details = {};
  delete events.at(-2).details.failure_code;
  add("openai.failed", 18, { step: 7, failure_code, http_status: 400 }, "late");
  run.error = "OpenAI could not confirm completion. Review the target app.";
  flow.version++;
  await page.setViewportSize({ width: 320, height: 760 });
  await page.reload();
  await card.getByText("Completion could not be verified").waitFor();
  assert.match(await card.innerText(), /Step 6.*exact reason wasn’t recorded/s);
  assert.doesNotMatch(await card.innerText(), /Approval|heading not visible|Firefox ESR/);
  await card.locator("summary").click();
  assert.match(await card.innerText(), /sample-6/);
  assert.doesNotMatch(await card.innerText(), /late|400|HEADING_NOT_VISIBLE/);
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));

  events.splice(0, events.length);
  add("action.completed", 2, { step: 1, index: 1, kind: "click" });
  add("action.started", 3, { step: 1, index: 2, kind: "type" });
  add("run.failed", 4, { failure_code: "AGENT_FAILED", step: 1, phase: "approved" });
  run.error = unsafe;
  await page.reload();
  await card.getByText("Computer reported an error").waitFor();
  assert.match(await timeline.innerText(), /Step 1.1.*Last confirmed action.*Step 1.2.*without a completion receipt/s);
  assert.match(await card.innerText(), /Approval was granted/);
  assert.equal(await card.locator("script").count(), 0);

  const stopped = events.pop();
  add("action.failed", 4, { step: 1, index: 2, kind: "type" });
  events.push({ ...stopped, id: events.length + 1 });
  await page.reload();
  await timeline.getByText("Action failed").waitFor();
  assert.doesNotMatch(await timeline.innerText(), /without a completion receipt/);

  unavailable = true;
  await page.reload();
  await page.locator("#history").getByText("No events").waitFor();
  await card.getByText(unsafe).waitFor();
  assert.equal(await timeline.locator(".receipt").count(), 0);
  unavailable = false;
  delete run.input;
  delete run.error;
  data.me = { username: "viewer", role: "viewer" };
  await page.reload();
  await page.getByText("Inputs and results require content access.").waitFor();
  assert.equal(await page.locator("#run-failure, #run-steps, [data-action^=retryRun]").count(), 0);
  assert.deepEqual(errors, []);
  await page.close();
};
