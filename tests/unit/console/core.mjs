import assert from "node:assert/strict";
import { test } from "node:test";
import { api, endpoint } from "../../../apps/console/core/api.js";
import { resetView, session, view } from "../../../apps/console/core/state.js";
import { canRun, visible } from "../../../apps/console/core/permissions.js";
import { online, poolSummary, restricted } from "../../../apps/console/core/computers.js";
import { pendingRuns } from "../../../apps/console/core/selectors.js";
import { esc, note, tag } from "../../../apps/console/components/markup.js";

// Each console test file runs in its own Node process.
globalThis.location = { search: "" };
globalThis.window = new EventTarget();
// The modal module binds its cancel and close listeners once on import.
const dialog = new EventTarget();
globalThis.document = { querySelector: () => dialog };

test("scope API calls and keep identity endpoints global", async (t) => {
  session.me = { workspace_id: 7 };
  assert.equal(endpoint("/runs"), "/api/workspaces/7/runs");
  location.search = "?workspace=12";
  assert.equal(endpoint("/settings/openai"), "/api/workspaces/12/settings/openai");
  for (const path of ["/login", "/sso/config", "/me", "/identity/mfa", "/identity/mfa/settings", "/users", "/settings/mail", "/workspaces/7/name"])
    assert.equal(endpoint(path), "/api" + path);
  const fetch = t.mock.method(globalThis, "fetch", async () => new Response(null, { status: 204 }));
  assert.equal(await api("/agents", { name: "Example" }), null);
  const [url, options] = fetch.mock.calls[0].arguments;
  assert.equal(url, "/api/workspaces/12/agents");
  assert.equal(options.credentials, "same-origin");
  assert.equal(options.cache, "no-store");
  assert.equal(options.method, "POST");
  assert.equal(options.headers["X-Relaydesk"], "1");
  assert.deepEqual(JSON.parse(options.body), { name: "Example" });
  location.search = "";
});

test("reject responses crossing an account change during fetch or decoding", async (t) => {
  t.mock.method(globalThis, "fetch", async () => {
    session.epoch++;
    return Response.json({ private: true });
  });
  await assert.rejects(api("/state"), /Session changed/);
  fetch.mock.mockImplementation(async () => ({
    ok: true, status: 200,
    async json() {
      session.epoch++;
      return { private: true };
    },
  }));
  await assert.rejects(api("/state"), /Session changed/);
});

test("distinguish rejected login, lost session, revoked workspace and invalid JSON", async (t) => {
  t.mock.method(console, "warn", () => {});
  const dispatch = t.mock.method(window, "dispatchEvent");
  t.mock.method(globalThis, "fetch", async () => Response.json({ detail: "Denied" }, { status: 401 }));
  await assert.rejects(api("/login", {}), /Denied/);
  assert.equal(dispatch.mock.callCount(), 0);
  await assert.rejects(api("/runs"), /sign in again/);
  fetch.mock.mockImplementation(async () => new Response("", { status: 403 }));
  await assert.rejects(api("/state?since=1"), /access changed/);
  assert.deepEqual(dispatch.mock.calls.map(c => c.arguments[0].type),
    ["relaydesk:unauthorized", "relaydesk:revoked"]);
  fetch.mock.mockImplementation(async () => new Response("broken"));
  await assert.rejects(api("/state"), /Unreadable response/);
});

test("workspace role, organization role and explicit permissions remain separate", () => {
  session.state = { access: {} };
  session.me = { role: "admin", org_admin: false, permissions: [] };
  assert.equal(visible("users"), false);
  assert.equal(visible("audit"), false);
  assert.equal(visible("members"), true);
  session.me = { role: "viewer", permissions: ["audit"] };
  assert.equal(visible("audit"), true);
  assert.equal(visible("members"), false);
  assert.equal(canRun(), false);
  session.me.role = "operator";
  assert.equal(canRun(), true);
});

test("pool readiness tracks permissions and refreshed power inventory", () => {
  const agent = { id: 2, online: true, enabled: true, platform: "linux", poll_mode: "managed", approved_apps: ["/editor"] };
  const flow = { app_paths: { linux: ["/editor"] } };
  session.state = { power: [{ agent_id: 2, phase: "stopping" }] };
  assert.equal(online(agent, flow), "Stopping");
  session.state.power = [{ agent_id: 2, phase: "offline" }];
  assert.equal(online(agent, flow), "Available");
  assert.equal(online({ ...agent, online: false }, flow), "Host offline");
  for (const [changes, label] of [
    [{ approved_apps: [] }, "App restrictions"], [{ platform: "windows" }, "App restrictions"],
    [{ availability: "locked" }, "Desktop locked"], [{ compatible: false }, "Update required"],
    [{ enabled: false }, "Disabled"], [{ busy: true }, "Busy"],
  ]) assert.equal(online({ ...agent, ...changes }, flow), label);
  assert.equal(restricted(agent, { restricted_agent_ids: [2] }), true);
  assert.equal(restricted({ ...agent, poll_mode: "desktop", path_filter: true }, flow), false);
  assert.equal(poolSummary([agent, { ...agent, busy: true }, null], flow), "1/3 ready · 2 online");
});

test("reset drafts, filters and run content and escape display values", () => {
  view.editor = view.outsideRun = { id: 1 };
  view.runFilters.q = "private";
  resetView();
  assert.equal(view.editor, null);
  assert.equal(view.outsideRun, null);
  assert.equal(view.runFilters.q, "");
  session.state = { runs: [{ status: "pending" }, { status: "failed" }] };
  assert.equal(pendingRuns().length, 1);
  session.state.pending = [];
  assert.deepEqual(pendingRuns(), []);
  assert.equal(esc(`<"&'>`), "&lt;&quot;&amp;&#39;&gt;");
  for (const render of [note, tag]) assert.doesNotMatch(render("<sample>"), /<sample>/);
});

test("coverage combines pages without counting skipped inner functions", async () => {
  const { mergeScript } = await import("../../smoke/coverage.cjs");
  const hits = new Uint8Array(8);
  const fn = (startOffset, endOffset, count) => ({
    ranges: [{ startOffset, endOffset, count }],
  });
  mergeScript(hits, [fn(2, 6, 0), fn(0, 7, 1)]);
  assert.deepEqual([...hits], [1, 1, 0, 0, 0, 0, 1, 0]);
  mergeScript(hits, [fn(0, 7, 0), fn(3, 5, 1)]);
  assert.deepEqual([...hits], [1, 1, 0, 1, 1, 0, 1, 0]);
});

test("the workspace picker marks the current workspace and offers the others", async (t) => {
  const { workspaceActions } = await import("../../../apps/console/features/workspaces/access.js");
  globalThis.lucide = { createIcons() {} };
  t.after(() => { delete globalThis.lucide; });
  dialog.showModal = t.mock.fn();
  session.me = { workspace_id: 1 };
  session.state = { workspaces: [
    { id: 1, name: "Budget <Team>", permissions: ["run"] },
    { id: 2, name: "HR", permissions: [] },
  ] };
  workspaceActions.spaces();
  assert.equal(dialog.showModal.mock.callCount(), 1);
  assert.match(dialog.innerHTML, /Budget &lt;Team&gt;.*>Current<.*HR.*switchSpace:2/s);
  assert.doesNotMatch(dialog.innerHTML, /switchSpace:1|newSpace/);
});

test("workflow summaries reflect access, available setup steps and saved approvals", async () => {
  const { listPage } = await import("../../../apps/console/pages.js");
  const { workflow } = await import("../../../apps/console/features/workflows/detail.js");
  resetView();
  view.page = "workflows";
  session.me = { role: "admin", workspace_id: 1 };
  session.state = { workflows: [], agents: [], skills: [], mailboxes: [] };
  assert.match(listPage(), /Add computer.*Configure OpenAI.*New workflow/s);
  session.state.agents.push({ id: 1, name: "Lab <Mac>", enabled: false, platform: "macos" });
  assert.match(listPage(), /Enable a computer/);
  session.state.openai_configured = true;
  session.state.model = "<model>";
  assert.match(listPage(), /Workspace model · &lt;model&gt;/);

  const flow = { id: 7, name: "Sample", skill_id: 1, agent_ids: [1], enabled: true,
    timeout: 180, max_steps: 40, loop_detection: 3, require_approval: true };
  session.state.workflows = [{ ...flow, approval: {}, email: { mailbox: "removed" } }];
  session.state.skills = [{ id: 1, plan: { steps: [{ name: "Private step" }] } }];
  assert.match(listPage(), /2 actions.*Mailbox unavailable/s);
  for (const role of ["viewer", "operator"]) {
    session.me = { role };
    const listing = listPage();
    assert.match(listing, /Timeout.*180 seconds/s);
    assert.equal(listing.includes(">Actions</span>"), role === "operator");
    assert.doesNotMatch(listing, /Private step|Mailbox unavailable|Manual|\d actions?|Triggers/i);
    const detail = workflow(flow);
    assert.match(detail, /Lab &lt;Mac&gt;/);
    assert.match(detail, /Max steps per run.*40.*Result review.*Required/s);
    assert.equal(detail.includes('data-action="launch:7"'), role === "operator");
    assert.doesNotMatch(detail, /class="editor"|data-insert|<model>|<Mac>/);
    assert.match(workflow({ ...flow, loop_detection: 1 }), />1 cycle</);
    assert.match(workflow({ ...flow, loop_detection: 0 }), /Loop detection.*>Off</s);
    assert.equal(view.editor, null);
  }
  session.state.workflows = [];
  assert.doesNotMatch(listPage(), /Add computer|Configure OpenAI|New workflow/);
});

test("email setup follows the initial workspace ID across renames", async () => {
  const { mailSummary } = await import("../../../apps/console/features/workflows/mail.js");
  const { triggerPanel } = await import("../../../apps/console/features/workflows/triggers.js");
  session.me = { role: "admin", org_admin: true, workspace_id: 1 };
  session.state = { mailboxes: [], mail_revision: 0, workspaces: [{ id: 1, name: "Invoices" }] };
  assert.match(mailSummary(), /Connect a mailbox for this workflow/);
  assert.match(triggerPanel({}), /Add email rule/);
  session.me.org_admin = false;
  assert.match(mailSummary(), /Ask an organization administrator/);
  session.me.workspace_id = 2;
  session.me.org_admin = true;
  assert.match(mailSummary(), /only in the initial workspace/);
  assert.doesNotMatch(mailSummary(), /Connect mailbox|Default/);
  assert.doesNotMatch(triggerPanel({}), /View settings|Add email rule/);
});
