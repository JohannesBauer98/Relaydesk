const { assert, origin, state, mock } = require("./console.cjs");

module.exports = async function historyRefresh(browser) {
  const page = await browser.newPage({ viewport: { width: 1200, height: 480 } });
  page.setDefaultTimeout(5000);
  const created_at = "2026-03-01T10:00:00Z";
  const run = { id: 8, workflow: "Weekly", workflow_id: 1, workflow_version: 3,
    status: "queued", source: "manual", created_at, input: "demo", last_event_id: 1 };
  const event = { id: 1, action: "action.started", target: "Computer", created_at };
  const data = { ...state, revision: "initial", me: { username: "test", role: "admin" }, runs: [run] };
  const requests = [];
  let total = 11;
  await page.route("**/*", (route, req) => {
    const { pathname, searchParams } = new URL(req.url());
    const ok = json => route.fulfill({ json });
    if (pathname === "/api/state") return ok(data);
    if (pathname === "/api/runs") {
      requests.push(Object.fromEntries(searchParams));
      return ok({ total, rows: Array.from({ length: Math.min(total, 10) }, (_, i) => ({ ...run, id: run.id + i })) });
    }
    if (pathname === "/api/runs/8/events") return ok([event]);
    if (pathname === "/api/runs/8") return ok(run);
    if (pathname === "/api/audit") return ok(searchParams.has("action") ? [] : [event]);
    return mock(route, req);
  });
  await page.goto(origin + "/#runs");
  const results = page.locator("#run-results");
  await results.getByText("Weekly · v3").first().waitFor();
  assert.match(await results.innerText(), /Unassigned/);
  assert.match(await results.innerText(), /Created /);
  await page.click("#run-search");
  await page.dispatchEvent("#run-search", "change");
  for (const order of ["ascending", "descending"]) {
    await page.click('[data-sort="id"]');
    await page.waitForSelector('th[aria-sort="' + order + '"] [data-sort="id"]');
  }
  total = 1;
  await page.click('[aria-label="Page 2"]');
  await results.getByText(/of 1 runs/).waitFor();
  assert.deepEqual(requests.slice(-2).map(r => r.page), ["2", "1"]);

  const races = await page.evaluate(async run => {
    const { sync } = await import("/sync.js");
    const table = document.querySelector("#run-table");
    const first = table.querySelector("tbody");
    const original = window.fetch;
    const queue = [];
    const flush = () => new Promise(resolve => requestAnimationFrame(() => resolve()));
    try {
      window.fetch = path => path.startsWith("/api/runs?") ?
        new Promise(resolve => queue.push(resolve)) : original(path);
      await sync();
      const quiet = queue.length;
      await sync(true);
      table.refresh(true);
      table.refresh(true);
      table.refresh(true);
      queue[0](Response.json({ rows: [], total: 0 }));
      queue[1](Response.json({ detail: "Outdated" }, { status: 500 }));
      await flush();
      const preserved = first.isConnected;
      queue[2](Response.json({ rows: [], total: 0 }));
      queue[3](Response.json({ rows: [run], total: 1 }));
      await flush();
      const unchanged = first.isConnected;
      table.refresh(true);
      queue[4](Response.json({ rows: [], total: 0 }));
      await flush();
      return { quiet, preserved, unchanged, replaced: !first.isConnected };
    } finally { window.fetch = original; }
  }, run);
  assert.deepEqual(races, { quiet: 0, preserved: true, unchanged: true, replaced: true });
  await results.getByText("No matching runs.").waitFor();

  await page.evaluate(() => { location.hash = "runs/8"; });
  await page.getByText(/Action started without a completion receipt/).waitFor();
  await page.click('[data-action="onlyAI"]');
  await page.getByText("No matching events recorded.").waitFor();
  await page.click('[data-action="onlyAI"]');
  await page.evaluate(async () => (await import("/sync.js")).sync());
  event.action = "openai.requested";
  event.id = run.last_event_id = 2;
  data.revision = "changed";
  await page.evaluate(async () => (await import("/sync.js")).sync());
  await page.waitForSelector('[data-event="2"]');
  await page.getByText("1 OpenAI request", { exact: true }).waitFor();
  data.runs = [];
  data.revision = "archived";
  const poll = () => page.evaluate(async () => (await import("/sync.js")).sync());
  await poll();
  await poll();
  run.status = "succeeded";
  await poll();
  await page.locator(".toolbar").getByText("Succeeded").waitFor();
  await poll();
  await page.click('nav a[href="#audit"]');
  await page.waitForSelector('[data-event="2"]');
  await page.click("#audit-export summary");
  await page.click("h1");
  assert.equal(await page.locator("#audit-export[open]").count(), 0);
  await page.click('[data-action="onlyAI"]');
  await page.getByText("No matching events recorded.").waitFor();
  await page.click('[data-action="onlyAI"]');
  await page.waitForSelector('[data-event="2"]');
  const audit = await page.evaluate(async () => {
    const { loadEvents, eventView } = await import("/features/audit/events.js");
    const fetch = window.fetch;
    const queue = [];
    try {
      window.fetch = () => new Promise(resolve => queue.push(resolve));
      const first = loadEvents(eventView);
      const second = loadEvents(eventView);
      const newest = loadEvents(eventView);
      queue[2](Response.json([]));
      await newest;
      queue[1](Response.json({ detail: "Outdated" }, { status: 500 }));
      table.refresh(true);
      queue[0](Response.json([{ id: 99 }]));
      await Promise.all([first, second]);
      return [eventView.error, eventView.rows, document.querySelector("#history").textContent];
    } finally { window.fetch = fetch; }
  });
  assert.equal(audit[0], null);
  assert.deepEqual(audit[1], []);
  assert.match(audit[2], /No matching events recorded/);
  await page.close();
};
