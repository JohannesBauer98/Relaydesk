const { assert, origin, state, mock, signIn, signOut } = require("./console.cjs");

async function runHistory(browser) {
  const p = await browser.newPage({ viewport: { width: 1660, height: 940 }, timezoneId: "UTC" });
  p.setDefaultTimeout(5000);
  signIn();
  const workflows = ["Current time in Berlin", "Sync inventory", "Export weekly report", "Check order status", "Archive invoices"];
  const agents = ["Mac mini", "Office PC", "Mac Studio"];
  const rows = Array.from({length: 1248}, (_, i) => {
    const k = [0,0,1,2,3,1,4,0,2,1][i % 10];
    return {
      id: 1248 - i, workflow_id: k + 1, workflow: workflows[k],
      agent_id: k % 3 + 1, computer: agents[k % 3], actor: "admin",
      source: ["manual","schedule","webhook"][k % 3],
      status: [0,4].includes(i % 10) ? "failed" : "succeeded",
      started_at: new Date(Date.UTC(2026,11,21,13,23,21) - i * 1200000).toISOString(),
    };
  });
  let interrupt = false;
  const named = names => names.map((name,i) => ({id:i+1,name}));
  await p.route("**/*", async (route, req) => {
    const url = new URL(req.url());
    if (url.pathname === "/api/state")
      return route.fulfill({json:{...state, workflows:named(workflows), agents:named(agents),
        runs:rows.slice(0,100).map(r => ({...r,created_at:r.started_at,last_event:"run."+r.status}))}});
    if (url.pathname !== "/api/runs") return mock(route,req);
    if (interrupt) {
      interrupt = false;
      return route.fulfill({status:503, json:{detail:"History unavailable"}});
    }
    const params = url.searchParams;
    const size = Number(params.get("size")), offset = (Number(params.get("page")) - 1) * size;
    const matches = rows.filter(r => (!params.get("q") || params.get("q") === "#"+r.id)
      && (!params.get("status") || params.get("status") === r.status)
      && (!params.get("source") || params.get("source") === r.source));
    if (params.get("direction") === "asc") matches.reverse();
    return route.fulfill({json:{total:matches.length, rows:matches.slice(offset,offset+size)}});
  });
  await p.goto(origin + "/#runs");
  if (process.env.RELAYDESK_REVIEW_IMAGE) {
    await p.waitForSelector('[aria-label="Page 125"]');
    await p.screenshot({path: process.env.RELAYDESK_REVIEW_IMAGE});
  }
  await p.click('[aria-label="Page 125"]');
  await p.waitForSelector('td:text-is("#8")');
  await p.fill("#run-search","#19");
  await p.waitForSelector('td:text-is("#19")');
  assert.equal(await p.locator("tbody tr").count(),1);
  await p.selectOption('[name=status]', "failed");
  await p.waitForSelector('text=No matching runs');
  await p.fill("#run-search","");
  await p.selectOption('[name=source]',"manual");
  await p.click('[data-sort=id]');
  await p.waitForSelector('td:text-is("#8")');
  await p.selectOption('[name=size]',"250");
  await p.waitForSelector("tbody tr:nth-child(249)");
  interrupt = true;
  const request = p.waitForRequest(req => req.url().includes("/api/runs?"));
  await p.selectOption('[name=dates]', "7");
  const dates = new URL((await request).url()).searchParams;
  assert.equal(Date.parse(dates.get("until")) - Date.parse(dates.get("since")), 7*86400000);
  await p.click("[data-retry]");
  await p.waitForSelector("tbody tr:nth-child(249)");
  await p.setViewportSize({width:390,height:844});
  assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await p.close();
  signOut();
}

module.exports = runHistory;
