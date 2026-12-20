/**
 * Isolated Chrome smoke test. All requests are intercepted in memory.
 * See docs/ui-tests.md for setup. Do not send test credentials to a server.
 */
const { chromium } = require(process.env.PLAYWRIGHT_CORE || "playwright-core");
const assert = require("node:assert/strict");
const path = require("node:path");
const origin = "http://127.0.0.1:8788";
const password = "sample-entry";
const unsafe = "<script>alert(0)</script>";
const state = {
  agents: [],
  users: [{ id: 1, username: "admin", role: "admin", enabled: true }],
  workflows: [],
  runs: [],
  audit: [],
  skills: [],
  model: "example",
  openai_configured: false,
};
let me = null;
async function api(route, req) {
  const url = req.url().slice(origin.length + 5);
  const body = req.postDataJSON();
  if (body) assert.equal(req.headers()["x-relaydesk"], "1");
  const ok = (json) => route.fulfill({ json });
  if (url === "me")
    return me
      ? ok(me)
      : route.fulfill({ status: 401, json: { detail: "Sign in required" } });
  if (url === "login") {
    assert.equal(body.password, password);
    me = state.users.find((u) => u.username === body.username);
    return ok(me);
  }
  if (url === "logout") {
    me = null;
    return ok({});
  }
  if (url === "state")
    return ok({
      ...state,
      pending: state.runs.filter((r) => r.status === "pending"),
    });
  if (["agents", "skills", "workflows", "users"].includes(url)) {
    const record = { id: state[url].length + 1, enabled: true, ...body };
    delete record.password;
    state[url].push(record);
    return ok({ token: "agent-token", ...record });
  }
  if (url === "workflows/1/webhook") {
    state.workflows[0].webhook = body.enabled;
    return ok({ secret: "webhook-secret" });
  }
  if (url === "workflows/1/run") {
    const r = {
      ...body,
      id: 1,
      status: "pending",
      workflow_id: 1,
      agent_id: 1,
      actor: me.username,
      source: "manual",
      result: unsafe,
    };
    state.runs.push(r);
    return ok(r);
  }
  if (url === "runs/1") return ok(state.runs[0]);
  if (url === "runs/1/review") {
    assert.equal(body.approve, true);
    state.runs[0].status = "approved";
    return ok(state.runs[0]);
  }
  throw new Error("Unexpected API path " + url);
}
async function mock(route, req) {
  assert.equal(new URL(req.url()).origin, origin);
  if (req.url().startsWith(origin + "/api/")) return api(route, req);
  const asset = new URL(req.url()).pathname.slice(1) || "index.html";
  if (asset === "favicon.ico") return route.fulfill({ status: 204 });
  assert.ok(["index.html", "style.css", "lucide.js", "app.js"].includes(asset));
  await route.fulfill({
    path: path.join(__dirname, "../ui", asset),
    headers: {
      "content-security-policy":
        "default-src 'self'; style-src 'self'; script-src 'self'",
    },
  });
}
async function smoke(browser) {
  const p = await browser.newPage({ viewport: { width: 1290, height: 815 } });
  const errors = [];
  p.on("pageerror", (error) => errors.push(String(error)));
  p.setDefaultTimeout(5000);
  await p.route("**/*", mock);
  await p.goto(origin);
  const click = (a) => p.click('[data-action="' + a + '"]');
  const nav = (a) => p.click('nav [href="#' + a + '"]');
  const field = (n, v) => p.fill('[name="' + n + '"]', v);
  const submit = () => p.click("dialog button[type=submit]");
  const login = async (name) => {
    await field("username", name);
    await field("password", password);
    await p.click(".login button");
    await p.waitForSelector("nav");
  };
  const expectSecret = async (value) => {
    await p.waitForSelector(".secret");
    assert.equal(await p.inputValue(".secret"), value);
    await p.click("dialog .primary");
    assert.equal(await p.locator(".secret").count(), 0);
  };
  await login("admin");
  await click("agent");
  await field("name", "Mac mini");
  await submit();
  await expectSecret("agent-token");
  await nav("skills");
  await click("skill");
  await field("name", "Search Google");
  await submit();
  await p.waitForSelector('[data-action="view:1"]');
  await click("skill");
  await field("name", "Read labels");
  await p.selectOption('[name="kind"]', "computer");
  await field("instructions", "Read the title.");
  await submit();
  await p.waitForSelector('[data-action="view:2"]');
  await nav("workflows");
  await click("flow");
  await field("name", "Search the public docs");
  await p.check('[name="require_approval"]');
  await submit();
  await p.waitForSelector(".node");
  assert.deepEqual(state.workflows[0].agent_ids, [1]);
  assert.equal(state.workflows[0].skill_id, 1);
  await click("hookon:1");
  await submit();
  await expectSecret("webhook-secret");
  await click("launch:1");
  await field("input", "test query");
  await submit();
  await p.waitForSelector(".run");
  assert.ok((await p.innerText(".run")).includes(unsafe));
  await nav("approvals");
  await p.getByText("Review", { exact: true }).click();
  await click("approve:1");
  await submit();
  await p.waitForSelector("text=Approved");
  await p.setViewportSize({ width: 375, height: 815 });
  for (const page of [
    "users",
    "approvals",
    "skills",
    "agents",
    "audit",
    "settings",
    "workflows",
  ]) {
    await nav(page);
    await p.waitForSelector(`nav [aria-current][href="#${page}"]`);
    assert.equal(await p.evaluate(() => document.body.scrollWidth), 375);
  }
  await nav("users");
  for (const role of ["viewer", "operator"]) {
    await click("user");
    await field("username", role);
    await field("password", password);
    await p.selectOption('[name="role"]', role);
    await submit();
    await p.waitForSelector('h3:text-is("' + role + '")');
  }
  for (const role of ["viewer", "operator"]) {
    await click("logout");
    await login(role);
    assert.equal(
      await p
        .locator(
          'nav [href="#users"], nav [href="#audit"], [data-action="flow"]',
        )
        .count(),
      0,
    );
    assert.equal(
      await p.locator('[data-action="launch:1"]').count(),
      Number(role === "operator"),
    );
  }
  assert.deepEqual(errors, []);
  console.log(
    "Relaydesk console smoke passed in Chrome using mock API responses.",
  );
}
(async () => {
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  try {
    await smoke(browser);
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
