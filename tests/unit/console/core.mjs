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

test("scope API calls and keep identity endpoints global", async (t) => {
  session.me = { workspace_id: 7 };
  assert.equal(endpoint("/runs"), "/api/workspaces/7/runs");
  location.search = "?workspace=12";
  assert.equal(endpoint("/settings/openai"), "/api/workspaces/12/settings/openai");
  for (const path of ["/login", "/sso/config", "/me", "/identity/mfa", "/users", "/settings/mail", "/workspaces/7/name"])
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
