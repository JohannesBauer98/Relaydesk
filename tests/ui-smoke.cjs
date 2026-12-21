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
  hosts: [],
  power: [],
  users: [{ id: 1, username: "admin", role: "admin", enabled: true }],
  workflows: [],
  runs: [],
  audit: [],
  skills: [],
  model: "gpt-6.2-sol",
  openai_models: ["gpt-6.2-sol", "gpt-6-luna"],
  openai_revision: 1,
  openai_configured: false,
  sso_enabled: true,
  mailboxes: ["finance", "support"].map((id) => ({
    id,
    label: id + "@example.org",
    provider: "graph",
    checked_at: "2026-02-01T10:00:00Z",
  })),
  mail_provider: "graph",
  mail_error: null,
  mail_checked_at: "2026-02-01T10:00:00Z",
};
let me = null;
async function api(route, req) {
  const url = req.url().slice(origin.length + 5);
  const body = req.postDataJSON();
  if (body) assert.equal(req.headers()["x-relaydesk"], "1");
  const ok = (json) => route.fulfill({ json });
  if (url === "sso/config")
    return ok({ enabled: state.sso_enabled, label: "Microsoft Entra ID" });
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
  if (url === "runs/1/events" || url.startsWith("audit?")) {
    const trace = {
      id: 12,
      created_at: "2026-02-01T10:00:00Z",
      actor: "system",
      target: "1",
      run_id: 1,
      action: "openai.completed",
      outcome: "succeeded",
      details: {
        step: 1,
        model: unsafe,
        openai_request_id: "req_test",
        request_preview: { model: unsafe, store: false },
        http_status: 200,
        total_tokens: 121,
        estimated_cost_usd: { input: 0.0002, output: 0.00021 },
      },
    };
    if (url === "runs/1/events") {
      const start = { ...trace, id: 11, action: "openai.requested", details: {} };
      return ok([start, trace, { ...start, id: 13 }, { ...trace, id: 14 },
        { ...trace, id: 15, action: "run.step", details: {} }]);
    }
    return ok(
      url.includes("action=openai.")
        ? [trace]
        : [trace, { ...trace, id: 13, action: "run.step", details: {} }],
    );
  }
  if (url === "settings/openai") {
    assert.equal(me.role, "admin");
    assert.equal(req.method(), "PUT");
    assert.equal(body.revision, state.openai_revision);
    if (body.api_key === "sample-rejected")
      return route.fulfill({ status: 422, json: { detail: "Check the API key" } });
    if (state.openai_configured) assert.ok(!("api_key" in body));
    else assert.equal(body.api_key, "sample-secret-1234");
    state.openai_configured = true;
    state.openai_key_suffix = "1234";
    state.model = body.model;
    state.openai_revision++;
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
  if (url === "agents/1/apps") {
    assert.equal(me.role, "admin");
    assert.equal(req.method(), "PUT");
    assert.deepEqual(body.manual, ["/Applications/Microsoft Excel.app"]);
    state.agents[0].approved_apps = body.paths;
    return ok(body);
  }
  if (url === "hosts") {
    assert.equal(me.role, "admin");
    state.hosts.push({
      ...body, id: 1, online: true, enabled: true,
      targets: [
        { key: "Office", provider: "wol", actions: ["wake"], status: "unknown" },
        { key: unsafe, provider: "parallels", actions: ["start", "resume", "suspend"], status: "suspended" },
        { key: "Cloud", provider: "azure", actions: ["start", "shutdown"], status: "off" },
        { key: "EC2", provider: "aws", actions: ["start", "shutdown"], status: "off" },
      ],
    });
    return ok({ id: 1, token: "host-token" });
  }
  if (url === "hosts/1") {
    assert.equal(me.role, "admin");
    assert.equal(req.method(), "DELETE");
    assert.equal(state.power.length, 0);
    return ok(state.hosts.pop());
  }
  if (url === "hosts/1/rotate") return ok({ token: "replacement" });
  if (url === "hosts/1/limits" || url === "hosts/1/enabled")
    return ok(Object.assign(state.hosts[0], body));
  if (url === "agents/1/power") {
    assert.equal(me.role, "admin");
    state.power = body.host_id === null ? [] : [{ ...body, agent_id: 1, status: "suspended" }];
    return ok({});
  }
  if (url === "workflows/1") {
    assert.equal(me.role, "admin");
    if (req.method() === "DELETE") return ok(state.workflows.pop());
    assert.equal(req.method(), "PUT");
    return ok(Object.assign(state.workflows[0], body));
  }
  if (url === "skills/2") {
    assert.equal(me.role, "admin");
    if (req.method() === "DELETE") return ok(state.skills.pop());
    assert.equal(req.method(), "PUT");
    return ok(Object.assign(state.skills[1], body));
  }
  if (url === "agents/1") {
    assert.equal(me.role, "admin");
    if (req.method() === "DELETE") return ok(state.agents.pop());
    assert.equal(req.method(), "PATCH");
    return ok(Object.assign(state.agents[0], body));
  }
  if (url === "workflows/1/webhook") {
    state.workflows[0].webhook = body.enabled;
    return ok({ secret: "webhook-secret" });
  }
  if (["workflows/1/schedule", "workflows/1/email"].includes(url)) {
    assert.equal(me.role, "admin");
    const key = url.split("/")[2];
    const value = { ...body, error: null };
    if (key === "schedule") value.next_at = "2026-02-02T08:00:00Z";
    state.workflows[0][key] = body.enabled ? value : null;
    return ok(value);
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
async function runHistory(browser) {
  const p = await browser.newPage({ viewport: { width: 1660, height: 940 }, timezoneId: "UTC" });
  p.setDefaultTimeout(5000);
  me = state.users[0];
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
  me = null;
}

async function managedApps(browser) {
  const p = await browser.newPage({ viewport: {width: 1360, height: 900} });
  p.setDefaultTimeout(5000);
  me = state.users[0];
  state.openai_configured = true;
  const paths = ["/System/Applications/Calculator.app", "/Applications/Sample Viewer.app",
    "/System/Applications/Preview.app", "/System/Applications/TextEdit.app"];
  state.agents = [{id: 1, name: "Office Mac", platform: "macos", enabled: true, online: true,
    poll_mode: "managed", desktop_apps: paths, manual_apps: {}, approved_apps: [paths[0]], desktop_readiness: "ready"}];
  state.skills = [{id: 1, name: "Read a document", kind: "computer", instructions: "Read the title."}];
  await p.route("**/*", mock);
  await p.goto(origin + "/#agents");
  await p.click('[data-action="editComputer:1"]');
  assert.equal(await p.innerText(".mode-cell"), "Managed desktop apps");
  for (const width of [320, 1360]) {
    await p.setViewportSize({width, height: 900});
    const footer = p.locator("dialog form .buttons");
    assert.ok(await footer.evaluate(el => {
      const centers = [...el.children].map(c => c.offsetTop + c.offsetHeight / 2);
      return el.scrollWidth <= el.clientWidth && Math.max(...centers) - Math.min(...centers) < 2;
    }));
  }
  await p.fill("[name=name]", "Unsaved");
  await p.click('[data-action="mode:1"]');
  assert.match(await p.innerText("dialog"), /full-screen screenshots/);
  await p.check('input[value="managed"]');
  assert.match(await p.innerText("dialog"), /last mode reported/);
  await p.getByText("Back to settings").click();
  assert.equal(await p.inputValue("[name=name]"), "Unsaved");
  assert.doesNotMatch(await p.innerText("dialog"), /1 of 4/);
  await p.click('[data-action="desktopApps:1"]');
  assert.doesNotMatch(await p.innerText("dialog"), /Detected apps|Sample Viewer|TextEdit/);
  assert.equal(await p.locator("dialog input[type=checkbox]").count(), 0);
  assert.deepEqual(await p.locator("#manual-apps code").allTextContents(), [paths[0]]);
  await p.click("#manual-apps button");
  assert.equal(await p.locator("#manual-apps .app-entry").count(), 0);
  for (const bad of ["https://example.com/Example.app", "file://host/Applications/Other.app",
                     "/Applications/../Other.app", "file:///Applications/a%2Fb.app", "file:///Applications/%ZZ.app"]) {
    await p.fill("#app-link", bad);
    await p.click("#add-app-link");
    assert.match(await p.innerText("#app-link-error"), /local/);
  }
  await p.fill("#app-link", "/Applications/Reader.app");
  await p.press("#app-link", "Enter");
  await p.click("#manual-apps button");
  assert.equal(await p.locator("#manual-apps .app-entry").count(), 0);
  await p.fill("#app-link", "file:///Applications/Microsoft%20Excel.app/");
  await p.click("#add-app-link");
  assert.equal(await p.innerText("#manual-apps code"), "/Applications/Microsoft Excel.app");
  await p.fill("#app-link", "/Applications/Microsoft Excel.app");
  await p.click("#add-app-link");
  assert.match(await p.innerText("#app-link-error"), /already/);
  await p.fill("#app-link", "");
  await p.setViewportSize({width:390,height:844});
  assert.ok(await p.locator("dialog").evaluate(el => el.scrollWidth <= el.clientWidth));
  await p.setViewportSize({width:1360,height:900});
  for (const path of [paths[0], paths[2]]) {
    await p.fill("#app-link", "file://" + path);
    await p.click("#add-app-link");
  }
  await p.fill("#app-link", paths[2]);
  await p.click("#add-app-link");
  assert.match(await p.innerText("#app-link-error"), /already/);
  await p.fill("#app-link", "");
  await p.click("dialog button[type=submit]");
  await p.waitForSelector("dialog", {state:"hidden"});
  assert.deepEqual(state.agents[0].approved_apps, [paths[0], paths[2]]);
  await p.click('nav [href="#workflows"]');
  await p.click('[data-action="flow"]');
  assert.equal(await p.locator("[data-pick]").count(), 2);
  await p.locator("[data-pick]").filter({hasText:"Preview"}).click();
  assert.equal(await p.innerText("#app-groups code"), paths[2]);
  assert.equal(await p.locator("[data-pick]").count(), 1);
  await p.setViewportSize({width:390,height:844});
  assert.ok(await p.locator("dialog").evaluate(el => el.scrollWidth <= el.clientWidth));
  await p.click("dialog form [data-action=close]");
  for (const [platform, path, url] of [
    ["windows", "C:\\Windows\\System32\\notepad.exe", "file:///C:/Windows/System32/notepad.exe"],
    ["linux", "/usr/bin/evince", "file:///usr/bin/evince"],
  ]) {
    Object.assign(state.agents[0], {platform, desktop_apps:[path], manual_apps:null, approved_apps:[]});
    await p.goto(origin + "/#agents");
    await p.reload();
    await p.click('[data-action="editComputer:1"]');
    await p.click('[data-action="desktopApps:1"]');
    assert.equal(await p.locator("#manual-apps .app-entry").count(), 0);
    await p.fill("#app-link", "file:///tmp/other");
    await p.click("#add-app-link");
    assert.match(await p.innerText("#app-link-error"), /not reported/);
    await p.fill("#app-link", url);
    await p.click("#add-app-link");
    assert.equal(await p.innerText("#manual-apps code"), path);
    await p.click("dialog form [data-action=close]");
  }
  await p.close();
  me = null;
  Object.assign(state, {agents: [], skills: [], openai_configured: false});
}

async function appPermissions(browser) {
  const p = await browser.newPage({ viewport: { width: 1380, height: 1000 } });
  p.setDefaultTimeout(5000);
  me = state.users[0];
  state.openai_configured = true;
  state.skills = [{ id: 1, name: "Read a PDF title", kind: "computer", instructions: "Read the title of the open document." }];
  const paths = {
    linux: ["/usr/bin/evince", "/usr/bin/okular"],
    macos: ["/System/Applications/Preview.app"],
    windows: ["C:\\Program Files\\SumatraPDF\\SumatraPDF.exe"],
  };
  state.agents = Object.keys(paths).map((platform, i) => ({
    id: i + 1, platform, name: ["Ubuntu VM", "Mac mini", "Windows VM"][i], enabled: true, online: true,
  }));
  await p.route("**/*", mock);
  await p.goto(origin + "/#workflows");
  const click = a => p.click(`[data-action="${a}"]`);
  await click("flow");
  await p.fill("[name=name]", "Review incoming reports");
  for (const box of await p.locator("[name=agent]").all()) await box.check();
  const group = os => p.locator(`#app-groups [data-os="${os}"]`);
  const edit = p.locator("#app-dialog");
  const save = () => edit.locator("[type=submit]").click();
  const shot = async name => {
    if (process.env.APP_SCREENS)
      await p.screenshot({path: `docs/images/app-access-${name}.png`});
  };
  await p.click("dialog button[type=submit]");
  await p.waitForSelector('dialog [role=alert]:text("Add at least")');
  for (const [os, entries] of Object.entries(paths)) {
    for (const path of entries) {
      await group(os).locator("[data-add]").click();
      await edit.locator("input").fill(path);
      if (os === "windows") await shot("add");
      await save();
    }
  }
  await p.uncheck("[name=agent][value='2']");
  assert.ok(await group("macos").isHidden());
  await p.check("[name=agent][value='2']");
  assert.equal(await p.locator("dialog form > [role=alert]").innerText(), "");
  await shot("after");
  await group("linux").locator("[data-edit='1']").click();
  await edit.locator("input").fill(paths.linux[0]);
  await save();
  await edit.getByText("This app is already on the list.").waitFor();
  await edit.locator("input").fill("relative");
  await save();
  await edit.getByText(/Enter a full local path/).waitFor();
  await edit.locator("input").fill("/usr/bin/atril");
  await save();
  await group("linux").getByText("atril", {exact:true}).waitFor();
  await group("linux").locator("[data-edit='1']").click();
  await edit.locator("input").fill(paths.linux[1]);
  await shot("edit");
  await save();
  await group("linux").locator("[data-remove='1']").click();
  await shot("remove");
  await edit.getByText("Cancel").click();
  assert.equal(await group("linux").locator(".app-entry").count(), 2);
  await group("linux").locator("[data-remove='1']").click();
  await save();
  paths.linux.pop();
  assert.equal(await group("linux").locator(".app-entry").count(), 1);
  await p.click("dialog button[type=submit]");
  await p.waitForSelector(".node");
  assert.deepEqual(state.workflows[0].app_paths, paths);
  await click("panel:1");
  await p.waitForSelector(".app-list");
  if (process.env.APP_SCREENS) {
    await p.setViewportSize({width: 1380, height: 1100});
    await p.waitForSelector("#toast:empty", {state:"attached"});
    await shot("details");
  }
  await click("manageApps:1");
  assert.equal(await group("linux").locator("code").innerText(), paths.linux[0]);
  await p.setViewportSize({width:390,height:844});
  assert.ok(await p.locator("dialog").evaluate(el => el.scrollWidth <= el.clientWidth));
  await group("windows").locator("[data-edit]").click();
  await p.keyboard.press("Escape");
  await edit.waitFor({state: "detached"});
  await group("windows").locator("[data-edit]").waitFor();
  await p.selectOption("[name=access]", "local");
  await p.click("dialog button[type=submit]");
  await p.waitForSelector("dialog", {state:"hidden"});
  assert.equal(state.workflows[0].app_paths, null);
  await p.close();
  me = null;
  Object.assign(state, {agents: [], skills: [], workflows: [], openai_configured: false});
}
async function smoke(browser) {
  const p = await browser.newPage({ viewport: { width: 1290, height: 815 } });
  const errors = [];
  p.on("pageerror", (error) => errors.push(String(error)));
  p.setDefaultTimeout(5000);
  await p.route("**/*", mock);
  await p.goto(origin + "/?sso_error=1");
  await p.waitForSelector("#sso a");
  assert.equal(await p.getAttribute("#sso a", "href"), "/api/sso/start");
  assert.match(await p.innerText("#sso a"), /Microsoft Entra ID/);
  assert.match(
    await p.innerText(".login [role=alert]"),
    /Single sign-on failed/,
  );
  assert.equal(new URL(p.url()).search, "");
  const click = (a) => p.click('[data-action="' + a + '"]');
  const nav = (a) => p.click('nav [href="#' + a + '"]');
  const checkTable = async (name, headers) => {
    const table = p.getByRole("table", { name, exact: true });
    assert.deepEqual(await table.getByRole("columnheader").allTextContents(), headers);
    const row = table.getByRole("row").nth(1);
    assert.equal(await row.getByRole("rowheader").count(), 1);
    assert.equal(await row.getByRole("cell").count(), headers.length - 1);
  };
  const skillHeaders = ["Skill", "Workflows", "Status", "Actions"];
  const workflowHeaders = ["Workflow", "Triggers", "Last run", "Status", "Actions"];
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
  assert.ok(!("mode" in state.agents[0]));
  await nav("agents");
  async function more(type, action) {
    await click("edit" + type + ":1");
    await p.click(".more-actions summary");
    await click(action + type + ":1");
  }
  await more("Computer", "view");
  assert.equal(await p.locator("dialog button").count(), 1);
  assert.deepEqual(await p.locator(".computer-table .flow-head span").allTextContents(),
    ["Computer", "Desktop mode", "Last seen", "Status", "Actions"]);
  await p.click(".pairing > summary");
  await p.click(".pairing summary:text('Managed desktop apps')");
  await p.click(".pairing summary:text-is('Desktop apps')");
  assert.match(await p.innerText("dialog"), /--managed-apps/);
  const pairing = await p.innerText("dialog");
  assert.doesNotMatch(pairing, /--start-url/);
  assert.match(pairing, /--desktop\b/);
  assert.doesNotMatch(pairing, /--list-desktop-apps/);
  assert.doesNotMatch(pairing, /--desktop-app /);
  await p.keyboard.press("Escape");
  await click("editComputer:1");
  assert.equal(await p.locator('[data-action="power:1"]').count(), 1);
  assert.equal(await p.locator('[data-action="switch:1"], [data-action="rotate:1"]').count(), 2);
  assert.equal(await p.inputValue("[name=name]"), "Mac mini");
  await field("name", "Linux PC");
  await p.selectOption("[name=platform]", "linux");
  await submit();
  await p.waitForSelector("text=Linux PC");
  assert.equal(state.agents[0].platform, "linux");
  await more("Computer", "delete");
  assert.match(await p.innerText("dialog"), /Linux PC/);
  await p.click("dialog form [data-action=close]");
  assert.equal(state.agents.length, 1);
  await more("Computer", "delete");
  await submit();
  await p.waitForSelector("text=No computers registered");
  await click("agent");
  await field("name", "Mac mini");
  await submit();
  await expectSecret("agent-token");
  await click("host");
  await field("name", "Office host");
  await field("max_running", "3");
  await p.selectOption("[name=example]", "aws");
  await submit();
  await p.waitForSelector("#host-example");
  assert.match(await p.innerText("#host-example"), /eu-central-1/);
  for (const code of ["parallels", "hyperv", "wol", "proxmox", "vsphere", "tart", "libvirt", "azure", "redfish", "ipmi"]) {
    await p.selectOption("[name=example]", code);
    const example = JSON.parse(await p.innerText("#host-example"));
    assert.equal(example.targets.office.provider, code);
    assert.ok(Object.keys(example.targets.office).length > 1);
  }
  await expectSecret("host-token");
  assert.deepEqual(await p.locator(".host-table .flow-head span").allTextContents(),
    ["Host", "Desktop mode", "Power control", "Last seen", "Status", "Actions"]);
  assert.match(await p.innerText(".provider-cell"), /Wake-on-LAN/);
  await more("Host", "view");
  assert.equal(await p.locator("dialog input[readonly]").count(), 2);
  assert.equal(await p.locator("dialog button").count(), 1);
  assert.equal(await p.locator("dialog script").count(), 0);
  await p.keyboard.press("Escape");
  await more("Host", "delete");
  assert.match(await p.innerText("dialog"), /Office host/);
  await p.click("dialog form [data-action=close]");
  assert.equal(state.hosts.length, 1);
  await click("editHost:1");
  assert.equal(await p.inputValue("[name=max_running]"), "3");
  await field("max_starts", "2");
  await submit();
  await p.waitForSelector("text=Host limits saved");
  assert.equal(state.hosts[0].max_starts, 2);
  await click("editHost:1");
  await p.click(".more-actions summary");
  await click("rotateHost:1");
  await submit();
  await expectSecret("replacement");
  for (const enabled of [false, true]) {
    await click("editHost:1");
    await p.click(".more-actions summary");
    await click("enableHost:1");
    await submit();
    await p.waitForSelector(enabled ? "text=Host enabled" : "text=Host disabled");
    assert.equal(state.hosts[0].enabled, enabled);
  }
  await click("editComputer:1");
  await click("power:1");
  assert.equal(await p.inputValue("[name=target]"), "");
  await p.selectOption("[name=target]", "Office");
  assert.equal(await p.locator("[name=idle_action]").count(), 0);
  await p.check("[name=auto_start]");
  await submit();
  await p.waitForSelector("text=Power settings saved");
  await click("editHost:1");
  assert.equal(await p.locator('[data-action="deleteHost:1"]').count(), 0);
  assert.match(await p.innerText("dialog"), /Not reported/);
  await p.keyboard.press("Escape");
  assert.equal(state.power[0].idle_action, "none");
  assert.equal(state.power[0].auto_start, true);
  await click("editComputer:1");
  await click("power:1");
  await click("unlink:1");
  await submit();
  await p.waitForSelector("text=Target unlinked");
  assert.equal(state.power.length, 0);
  await click("editComputer:1");
  await click("power:1");
  for (const target of ["Cloud", "EC2"]) {
    await p.selectOption("[name=target]", target);
    assert.equal(await p.locator("[name=auto_resume]").count(), 0);
    await p.selectOption("[name=idle_action]", "shutdown");
  }
  await p.selectOption("[name=target]", unsafe);
  assert.equal(await p.locator("dialog script").count(), 0);
  await p.selectOption("[name=idle_action]", "suspend");
  await field("idle_minutes", "15");
  await submit();
  await p.waitForSelector("text=Suspended");
  assert.equal(await p.locator("main script").count(), 0);
  assert.equal(state.power[0].auto_resume, true);
  await click("editComputer:1");
  await click("power:1");
  assert.equal(await p.inputValue("[name=idle_minutes]"), "15");
  await p.click("dialog form [data-action=close]");
  await nav("skills");
  await click("skill");
  assert.equal(await p.locator("[name=kind]").count(), 0);
  await field("name", "Read documents");
  await field("instructions", "Read document titles.");
  await submit();
  await p.waitForSelector('[data-action="viewSkill:1"]');
  await checkTable("Skills", skillHeaders);
  await click("filter:1");
  await p.fill("#flow-search", "documents");
  await click("skill");
  await p.click("dialog form [data-action=close]");
  assert.equal(await p.inputValue("#flow-search"), "documents");
  assert.equal(await p.innerText(".flow-tabs [aria-pressed=true]"), "In use 0");
  await click("skill");
  await field("name", "Read labels");
  await field("instructions", "Read the title.");
  await submit();
  await p.waitForSelector('[data-action="viewSkill:2"]');
  assert.equal(await p.inputValue("#flow-search"), "");
  assert.equal(await p.innerText(".flow-tabs [aria-pressed=true]"), "All 2");
  await click("editSkill:2");
  assert.equal(await p.inputValue('[name="instructions"]'), "Read the title.");
  await field("name", "Read headings");
  await field("description", "Review headings");
  await field("instructions", "Read headings only.");
  await submit();
  await p.waitForSelector("text=Review headings");
  assert.equal(state.skills[1].kind, undefined);
  await p.fill("#flow-search", "REVIEW");
  assert.ok(await p.isHidden('[data-action="viewSkill:1"]'));
  await click("filter:1");
  await p.waitForSelector("#no-flows:text('No matching skills')");
  await click("filter:2");
  await p.waitForSelector('[data-action="viewSkill:2"]');
  await p.fill("#flow-search", "");
  await click("filter:0");
  await click("deleteSkill:2");
  await p.click("dialog form [data-action=close]");
  assert.equal(state.skills.length, 2);
  await click("deleteSkill:2");
  await submit();
  await p.waitForSelector('[data-action="viewSkill:2"]', { state: "detached" });
  assert.equal(state.skills.length, 1);
  state.openai_configured = true;
  await nav("workflows");
  await click("flow");
  await field("name", "Search the public docs");
  await p.selectOption("[name=access]", "local");
  await p.check('[name="require_approval"]');
  await submit();
  await p.waitForSelector(".node");
  assert.deepEqual(state.workflows[0].agent_ids, [1]);
  assert.equal(state.workflows[0].skill_id, 1);
  await click("hookon:1");
  await submit();
  await expectSecret("webhook-secret");
  await click("schedule:1");
  await field("timezone", "Europe/Berlin");
  await field("input", "check schedule");
  await field("cron", "0 9 *");
  await submit();
  await p.waitForSelector("dialog [role=alert]:text('five-field')");
  await p.selectOption('[name="preset"]', "0 9 * * 1-5");
  await submit();
  await p.waitForSelector('[data-action="removeschedule:1"]');
  assert.equal(state.workflows[0].schedule.cron, "0 9 * * 1-5");
  assert.equal(state.workflows[0].schedule.timezone, "Europe/Berlin");
  assert.match(await p.innerText(".panel"), /Next run .*09:00/);
  await click("schedule:1");
  assert.equal(await p.inputValue('[name="input"]'), "check schedule");
  await field("cron", "5 15 * * *");
  assert.equal(await p.inputValue('[name="preset"]'), "custom");
  await submit();
  await p.waitForSelector("text=5 15 * * *");
  await click("email:1");
  await p.selectOption("[name=mailbox]", "support");
  await field("sender", "reports@example.org");
  await field("subject", unsafe);
  await field("input", "check email");
  await submit();
  await p.waitForSelector('[data-action="removeemail:1"]');
  assert.equal(state.workflows[0].email.input, "check email");
  assert.equal(state.workflows[0].email.input_mode, "fixed");
  assert.ok((await p.innerText(".panel")).includes(unsafe));
  assert.equal(await p.locator(".panel script").count(), 0);
  await click("email:1");
  assert.equal(await p.inputValue('[name="sender"]'), "reports@example.org");
  assert.equal(await p.inputValue("[name=mailbox]"), "support");
  await p.selectOption("[name=input_mode]", "subject");
  assert.ok(await p.isHidden("[name=input]"));
  await submit();
  await p.waitForSelector("text=Use subject as input");
  assert.equal(state.workflows[0].email.input, "");
  await nav("workflows");
  await nav("skills");
  await p.waitForSelector(".skills-list");
  assert.equal(await p.innerText(".flow-row[data-status] > :nth-child(2)"), "1");
  assert.equal(await p.locator('[data-action="deleteSkill:1"]').count(), 0);
  await click("filter:2");
  await p.waitForSelector("#no-flows");
  await click("filter:1");
  await p.fill("#flow-search", "read documents");
  await click("viewSkill:1");
  await p.click("dialog [data-action=close]");
  await nav("workflows");
  await p.waitForSelector(".workflows-list");
  await checkTable("Workflows", workflowHeaders);
  assert.equal(await p.inputValue("#flow-search"), "");
  assert.equal(await p.innerText(".flow-tabs [aria-pressed=true]"), "All 1");
  await p.fill("#flow-search", "missing");
  await p.waitForSelector("#no-flows");
  await p.fill("#flow-search", "support");
  await click("filter:2");
  await p.waitForSelector("#no-flows");
  await click("filter:0");
  await click("editFlow:1");
  assert.ok(await p.isChecked("[name=require_approval]"));
  await field("name", "Updated workflow");
  await submit();
  await p.waitForSelector("h1:text-is('Updated workflow')");
  assert.equal(state.workflows[0].email.mailbox, "support");
  assert.ok(state.workflows[0].schedule && state.workflows[0].webhook);
  await click("deleteFlow:1");
  await p.click("dialog form [data-action=close]");
  assert.equal(state.workflows.length, 1);
  await p.setViewportSize({ width: 375, height: 815 });
  assert.equal(await p.evaluate(() => document.body.scrollWidth), 375);
  for (const kind of ["schedule", "email"]) {
    await click("remove" + kind + ":1");
    await submit();
    await p.waitForSelector('[data-action="remove' + kind + ':1"]', {
      state: "detached",
    });
    assert.equal(state.workflows[0][kind], null);
  }
  const boxes = state.mailboxes;
  state.mailboxes = [];
  state.mail_provider = null;
  await click("refresh");
  await p.waitForSelector("text=Set MAIL_PROVIDER");
  assert.equal(await p.locator('[data-action="email:1"]').count(), 0);
  await p.setViewportSize({ width: 1290, height: 815 });
  await click("launch:1");
  await field("input", "test query");
  await submit();
  await p.waitForSelector(".run");
  assert.ok((await p.innerText(".run")).includes(unsafe));
  await click("onlyAI");
  await p.waitForSelector("#history summary");
  assert.equal(await p.innerText("#run-cost"), "$0.0008");
  const completed = p.locator('[data-event="12"] summary');
  assert.match(await completed.innerText(), /121 tokens · \$0.0004/);
  assert.doesNotMatch(await p.innerText("#history"), /Estimated input cost/);
  await completed.click();
  assert.match(await p.innerText("#history"), /Estimated output cost/);
  assert.match(await p.innerText("#history"), /req_test/);
  assert.match(await p.innerText("#history pre"), /"store": false/);
  await p.setViewportSize({ width: 375, height: 815 });
  assert.equal(await p.evaluate(() => document.body.scrollWidth), 375);
  await p.setViewportSize({ width: 1290, height: 815 });
  assert.equal(await p.locator("#history details").count(), 4);
  assert.ok((await p.innerText("#history")).includes(unsafe));
  await p.click('a[href="#audit/1"]');
  await p.waitForSelector("#history summary");
  assert.equal(await p.inputValue("#filters [name=run_id]"), "1");
  await p.selectOption("#filters [name=range]", "24");
  await p.selectOption("#filters [name=outcome]", "succeeded");
  await p.fill("#filters [name=actor]", "system");
  await p.click('[aria-controls="advanced"]');
  await p.fill("#filters [name=workflow_id]", "3");
  await p.fill("#filters [name=agent_id]", "5");
  await p.fill("#filters [name=q]", unsafe);
  await p.waitForSelector("#history summary");
  assert.equal(await p.locator("#chips script").count(), 0);
  assert.ok((await p.innerText("#chips")).includes(unsafe));
  await p.click("#audit-export summary");
  for (const format of ["csv", "json"]) {
    const url = new URL(await p.locator(`#audit-export a[href$="${format}"]`).getAttribute("href"), origin);
    const params = url.searchParams;
    assert.ok(Math.abs(Date.now() - Date.parse(params.get("since")) - 86400000) < 10000);
    params.delete("since");
    assert.deepEqual(Object.fromEntries(params), {
      run_id: "1", workflow_id: "3", agent_id: "5", q: unsafe,
      actor: "system", outcome: "succeeded", before: "13", export: format,
    });
  }
  await p.click('[data-remove="actor"]');
  assert.equal(await p.inputValue("#filters [name=actor]"), "");
  await p.selectOption("#filters [name=range]", "custom");
  await p.fill("[name=since]", "2026-02-02T10:00");
  await p.fill("[name=until]", "2026-02-01T10:00");
  await p.waitForSelector("#history .note");
  assert.ok(await p.isHidden("#audit-export"));
  await p.fill("[name=until]", "2026-02-03T10:00");
  await p.waitForSelector("#history summary");
  const since = await p.evaluate(() => new Date("2026-02-02T10:00").toISOString());
  const csv = new URL(await p.locator("#audit-export a").first().getAttribute("href"), origin);
  assert.equal(csv.searchParams.get("since"), since);
  await click("clearEvents");
  await p.waitForSelector("#history summary");
  assert.equal(await p.locator("#chips button").count(), 0);
  assert.equal(await p.inputValue("#filters [name=range]"), "");
  assert.equal(await p.inputValue("#filters [name=run_id]"), "");
  await click("onlyAI");
  await p.waitForSelector("text=All events");
  await p.waitForSelector("#history summary");
  assert.equal(await p.locator("#history details").count(), 1);
  await p.click("#history summary");
  await p.click('#history [href="#runs/1"]');
  await p.waitForSelector(".run");
  state.runs[0].status = "queued";
  Object.assign(state.power[0], { run_id: 1, phase: "waiting", readiness: "locked", status: "running" });
  await click("refresh");
  await p.waitForSelector("text=Preparing computer");
  assert.match(await p.innerText(".run"), /Desktop locked/);
  state.runs[0].status = "pending";
  Object.assign(state.power[0], { run_id: null, phase: null, readiness: "ready" });
  await click("refresh");
  await p.waitForSelector("text=Preparing computer", {state: "detached"});
  await nav("approvals");
  await p.getByText("Review", { exact: true }).click();
  await click("approve:1");
  await submit();
  await p.waitForSelector("text=Approved");
  state.openai_configured = false; // Exercise initial key setup below.
  await p.reload();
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
    if (page === "skills") await checkTable("Skills", skillHeaders);
    if (page === "workflows") await checkTable("Workflows", workflowHeaders);
    if (page === "settings") {
      assert.equal(await p.locator('[data-action="password"]').count(), 1);
      assert.ok((await p.innerText("main")).includes("Single sign-on"));
      assert.ok((await p.innerText("main")).includes("MAIL_PROVIDER"));
      await click("openai");
      await field("api_key", "sample-rejected");
      await submit();
      await p.waitForSelector('dialog [role=alert]:text("Check the API key")');
      await field("api_key", "sample-secret-1234");
      await submit();
      await p.waitForSelector('text=Key configured');
      await click("openai");
      assert.equal(await p.inputValue("[name=api_key]"), "");
      assert.match(await p.innerText("dialog"), /1234/);
      await p.click("#replace-key");
      await field("api_key", "sample-discarded");
      await p.click("#replace-key");
      assert.equal(await p.inputValue("[name=api_key]"), "");
      await p.selectOption("[name=model]", "gpt-6-luna");
      await submit();
      await p.waitForSelector("text=Model · gpt-6-luna");
    }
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
  state.mailboxes = boxes;
  state.mail_provider = "graph";
  state.users.find((u) => u.username === "viewer").sso = true;
  for (const role of ["viewer", "operator"]) {
    await click("logout");
    await login(role);
    assert.equal(
      await p
        .locator(
          'nav [href="#users"], nav [href="#audit"], [data-action="flow"], [data-action="editFlow:1"], [data-action="deleteFlow:1"]',
        )
        .count(),
      0,
    );
    assert.equal(
      await p.locator('[data-action="launch:1"]').count(),
      Number(role === "operator"),
    );
    await p.click('a[href="#workflows/1"]');
    await p.waitForSelector(".node");
    assert.equal(
      await p
        .locator('[data-action="schedule:1"],[data-action="email:1"]')
        .count(),
      0,
    );
    await nav("skills");
    await p.waitForSelector('[data-action="viewSkill:1"]');
    assert.equal(await p.locator('[data-action="skill"], [data-action="editSkill:1"], [data-action="deleteSkill:1"]').count(), 0);
    await nav("agents");
    await p.waitForSelector('nav [aria-current][href="#agents"]');
    await p.waitForSelector('[data-action="viewComputer:1"]');
    assert.equal(await p.locator('[data-action="editComputer:1"], [data-action="deleteComputer:1"]').count(), 0);
    assert.equal(await p.locator('[data-action="host"], [data-action="power:1"], [data-action="editHost:1"], [data-action="viewHost:1"], [data-action="deleteHost:1"]').count(), 0);
    await nav("settings");
    await p.waitForSelector('nav [aria-current][href="#settings"]');
    assert.equal(
      await p.locator('[data-action="password"]').count(),
      Number(role === "operator"),
    );
    assert.equal(await p.locator('[data-action="openai"]').count(), 0);
    assert.match(await p.innerText("main"), /Microsoft Graph/);
  }
  await click("logout");
  await login("admin");
  await nav("agents");
  await click("editComputer:1");
  await click("power:1");
  await click("unlink:1");
  await submit();
  await p.waitForSelector("text=0 linked computers");
  await more("Host", "delete");
  await submit();
  await p.waitForSelector("text=No hosts connected");
  assert.equal(state.hosts.length, 0);
  await nav("workflows");
  await click("deleteFlow:1");
  await submit();
  await p.waitForSelector(".setup");
  assert.equal(state.workflows.length, 0);
  state.sso_enabled = false;
  await click("logout");
  await p.waitForSelector(".login");
  assert.equal(await p.locator("#sso a").count(), 0);
  assert.deepEqual(errors, []);
  console.log(
    "Relaydesk console smoke passed in Chrome using mock API responses.",
  );
}
(async () => {
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  try {
    await runHistory(browser);
    await managedApps(browser);
    await appPermissions(browser);
    await smoke(browser);
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
