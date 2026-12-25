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
  openai_revision: 1,
  openai_configured: false,
  sso_enabled: true,
  mailboxes: ["finance", "support"].map((id) => ({
    id,
    label: id + "@example.org",
    provider: "graph",
    checked_at: "2026-02-01T10:00:00Z",
  })),
  mail_revision: 0,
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
  if (url === "settings/openai/models") {
    assert.equal(req.method(), "POST");
    if (body.api_key === "sample-rejected")
      return route.fulfill({ status: 422, json: { detail: "Check the API key" } });
    if (state.openai_configured) assert.deepEqual(body, {});
    else assert.equal(body.api_key, "sample-secret-1234");
    return ok({ models: ["dynamic-model", "gpt-6-luna"] });
  }
  if (url === "settings/mail") {
    assert.equal(me.role, "admin");
    assert.equal(req.method(), "PUT");
    assert.equal(body.revision, state.mail_revision++);
    if (body.connection) {
      const { secret, label, provider, ...connection } = body.connection;
      assert.equal(provider, "imap");
      assert.equal(connection.imap_port, "993");
      assert.equal(secret, body.id ? undefined : "sample-mail");
      state.mailboxes = [{ id: "sample", label, provider, connection: { label, ...connection } }];
    } else {
      assert.equal(body.id, "sample");
      state.mailboxes = [];
    }
    return ok({});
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
  if (url.startsWith("state?include_audit=false&since=")) {
    if (!me) return route.fulfill({ status: 401, json: {} });
    return ok({
      ...state,
      me,
      pending: state.runs.filter((r) => r.status === "pending"),
    });
  }
  if (body?.plan && (url === "workflows" || url === "workflows/1")) {
    assert.equal(me.role, "admin");
    assert.ok(!("app_paths" in body));
    const id = url === "workflows" ? state.skills.length + 1 : state.workflows[0].skill_id;
    state.skills[id - 1] = { id, kind: "computer", plan: { result: "", ...body.plan } };
    body.skill_id = id;
    delete body.plan;
  }
  if (["agents", "workflows", "users"].includes(url)) {
    const record = { id: state[url].length + 1, enabled: true, ...body };
    delete record.password;
    state[url].push(record);
    return ok({ token: "agent-token", ...record });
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
  if (asset === "assets/favicon.ico") return route.fulfill({ status: 204 });
  assert.match(asset, /^(?:index\.html|(?:[a-z-]+\/)*[a-z-]+\.(?:js|css))$/);
  await route.fulfill({
    path: path.join(__dirname, "../../apps/console", asset),
    headers: {
      "content-security-policy":
        "default-src 'self'; style-src 'self'; script-src 'self'",
    },
  });
}

module.exports = { assert, origin, password, unsafe, state, mock, signIn: () => { me = state.users[0]; }, signOut: () => { me = null; } };
