const { assert, origin, state, mock } = require("./console.cjs");

module.exports = async function workflowBoundaries(browser) {
  const page = await browser.newPage();
  page.setDefaultTimeout(5000);
  const data = { ...state, me: { username: "admin", role: "admin" }, workflows: [] };
  await page.route("**/*", (route, req) => new URL(req.url()).pathname === "/api/state"
    ? route.fulfill({ json: data }) : mock(route, req));
  await page.goto(origin + "/#workflows");
  await page.locator("nav").first().waitFor();
  const gate = await page.evaluate(async () => {
    const { session } = await import("/core/state.js");
    const { approvalError, approvalPanel, approvalGraph } = await import("/features/workflows/approval.js");
    const rule = { reviewers: ["user:1"], action: "Pay <b>", instructions: "Review",
      minutes: 1, recipients: ["user:2"], escalators: [], final_minutes: 1440, on_timeout: "escalate" };
    session.state.approval_directory = [{ key: "user:1", name: "One" }, { key: "user:2", name: "Two" }];
    const cases = [{}, { instructions: " " }, { reviewers: [] }, { recipients: [] },
      { recipients: ["user:1"] }, { minutes: 1.5 }, { final_minutes: 1441 }, { escalators: ["missing"] }];
    const errors = cases.map(change => approvalError({ ...rule, ...change }));
    const graph = approvalGraph(rule, "approval", true);
    session.state.approval_directory = [];
    const panel = approvalPanel({ ...rule, reviewers: [], mode: "desktop" });
    return { errors, graph, panel };
  });
  assert.deepEqual(gate.errors, [
    "", "Enter the proposed action and instructions.", "Choose at least one reviewer.",
    "Choose different escalation recipients.", "Choose different escalation recipients.",
    "Enter a whole number of minutes from 1 to 1440.", "Enter a whole number of minutes from 1 to 1440.",
    "Remove unavailable reviewers.",
  ]);
  assert.match(gate.graph, /Pay &lt;b&gt;/);
  assert.match(gate.graph, /No decision after 1 minute</);
  assert.match(gate.panel, /No eligible workspace reviewers/);
  assert.match(gate.panel, /Approved instructions/);

  const history = await page.evaluate(async () => {
    const { historyPanel, comparison } = await import("/features/workflows/versions.js");
    const definition = { name: "A", kind: "computer", plan: { steps: [] }, agent_ids: [1] };
    const left = { version: 3, definition };
    const right = { version: 1, definition: { ...definition, name: "A <b>", agent_ids: [2],
      plan: { steps: [{ name: "Task", instructions: "Create" }], result: "done" },
      approval: { minutes: 1, reviewers: ["One", "Two"] } } };
    const editor = { data: definition, version: 3, history: { rows: [left, right], count: 2 } };
    return [historyPanel({}), historyPanel(editor),
      comparison({ ...editor, comparison: { left, right } }),
      comparison({ ...editor, comparison: { left, right: left } }),
      historyPanel({ ...editor, version: 1, history: { rows: [right], count: 1 } }),
      comparison({ ...editor, comparison: { left, right: { version: 1, definition: { ...definition, name: "B" } } } })];
  });
  assert.match(history[0], /Loading version history/);
  assert.match(history[1], /Created workflow/);
  assert.match(history[2], /Not present/);
  assert.match(history[2], /Recorded computer IDs differ/);
  assert.match(history[2], /One, Two/);
  assert.match(history[2], /&lt;b&gt;/);
  assert.match(history[3], /No differences/);
  assert.doesNotMatch(history[3], /data-version-action="restore"/);

  assert.match(history[4], />1 version</);
  assert.doesNotMatch(history[4], /Show older versions/);
  assert.match(history[5], />1 change</);

  const access = await page.evaluate(async () => {
    const { session } = await import("/core/state.js");
    const { poolOptions } = await import("/features/workflows/editor.js");
    const { appSummary } = await import("/features/workflows/applications.js");
    const { accessLabel } = await import("/features/workflows/creation.js");
    const { online, restricted, powerLabel, agentVersion } = await import("/core/computers.js");
    const machines = ["full", "desktop", "managed", "unknown"].map((poll_mode, index) =>
      ({ id: index + 1, poll_mode, platform: "linux", name: "PC " + index, enabled: true }));
    session.state.agents = machines;
    session.state.power = [{ agent_id: 1, phase: "stopping" }, { agent_id: 2, status: "off" },
      { agent_id: 3, phase: "timeout" }];
    session.state.access = { computer_pools: [{ id: 9, name: "Lab", agent_ids: [2, 4] }] };
    const pool = document.createElement("div");
    pool.id = "pool";
    pool.innerHTML = poolOptions({ agent_ids: [1] });
    document.body.append(pool);
    const picker = pool.querySelector("select");
    picker.dispatchEvent(new Event("change", { bubbles: true }));
    picker.value = "9";
    picker.dispatchEvent(new Event("change", { bubbles: true }));
    const selected = [...pool.querySelectorAll(":checked[name=agent]")].map(el => el.value);
    const flow = { app_paths: { linux: ["/bin/tool"] } };
    return {
      selected, online: machines.map(machine => online(machine)),
      labels: [accessLabel([]), accessLabel(machines), ...machines.map(m => accessLabel([m]))],
      blocked: [restricted(machines[1], flow), restricted({ ...machines[1], path_filter: true }, flow),
        restricted({ ...machines[2], approved_apps: ["/bin/tool"] }, flow)],
      summary: appSummary(flow, machines), waiting: powerLabel({ phase: "waiting" }),
      version: agentVersion({ agent_version: "test" }),
    };
  });
  assert.deepEqual(access.selected, ["2", "4"]);
  assert.deepEqual(access.online, ["Stopping", "Powered off", "Power request timed out", "Offline"]);
  assert.deepEqual(access.labels, ["No computers", "Per computer", "Full desktop access", "Local settings",
    "No apps allowed", "Not reported"]);
  assert.deepEqual(access.blocked, [true, false, false]);
  assert.match(access.summary, /older workflow/);
  assert.equal(access.waiting, "Waiting for agent");
  assert.match(access.version, /Unverified/);

  const degraded = await page.evaluate(async () => {
    const { session } = await import("/core/state.js");
    const { mailSummary, mailboxStatus } = await import("/features/workflows/mail.js");
    const { triggerPanel } = await import("/features/workflows/triggers.js");
    const { appName, appSummary } = await import("/features/workflows/applications.js");
    const { accessLabel } = await import("/features/workflows/creation.js");
    const { runDetail } = await import("/features/runs/detail.js");
    const { resetEvents } = await import("/features/audit/events.js");
    const { approvalError } = await import("/features/workflows/approval.js");
    const rule = { reviewers: ["absent"], escalators: [], recipients: [], minutes: 1,
      action: "Example", instructions: "Review", on_timeout: "stop" };
    delete session.state.approval_directory;
    session.state.mailboxes = [{ id: "missing", label: "Pending" },
      { id: "broken", label: "Broken", error: "Sync failed" }];
    const flow = { id: 8, name: "Sample", enabled: true, email: { mailbox: "removed", sender: "demo@example.org" },
      schedule: { cron: "0 * * * *", timezone: "Invalid/Zone", next_at: "2026-03-01T10:00:00Z" } };
    const pending = mailSummary(), status = mailboxStatus(), fallback = triggerPanel(flow);
    session.me.role = "viewer";
    const readOnly = appSummary(flow, session.state.agents);
    const paused = triggerPanel({ ...flow, enabled: false });
    const run = { id: 1, input: "input", status: "awaiting_approval", result: "Hidden until done",
      approval: { rule, stage: 1, requester: 9 } };
    const waiting = runDetail(run);
    const complete = runDetail({ ...run, status: "succeeded" });
    resetEvents();
    return { readOnly, pending, status, fallback, paused, waiting, complete, problem: approvalError(rule),
      path: appName("/folder/"), label: accessLabel([{ poll_mode: "managed", approved_apps: ["a", "b"] }]) };
  });
  assert.equal(degraded.readOnly, "");
  assert.match(degraded.pending, /Waiting for a successful inbox check/);
  assert.match(degraded.status, /Connecting…/);
  assert.match(degraded.status, /Sync failed/);
  assert.match(degraded.status, /tag red/);
  assert.match(degraded.fallback, /browser time/);
  assert.match(degraded.fallback, /Mailbox unavailable/);
  assert.match(degraded.fallback, /Select a configured mailbox/);
  assert.doesNotMatch(degraded.fallback, /data-action="email:8"/);
  assert.match(degraded.paused, /Paused/);
  assert.match(degraded.waiting, /No reported allowlist/);
  assert.doesNotMatch(degraded.waiting, /Hidden until done|Approve action|Audit log/);
  assert.match(degraded.complete, /Hidden until done/);
  assert.equal(degraded.problem, "Remove unavailable reviewers.");
  assert.equal(degraded.path, "/folder/");
  assert.equal(degraded.label, "2 selected apps");

  const costs = await page.evaluate(async () => {
    const { formatCost, runCost } = await import("/features/audit/cost.js");
    const event = { action: "openai.completed", details: { estimated_cost_usd: { input: 0.1, output: 0.4 } } };
    return [formatCost(0.00001), runCost([event], 2), runCost([event, { action: "openai.failed" }], 2),
      runCost([event, event], 2)];
  });
  assert.deepEqual(costs, ["<$0.0001", null, null, 1]);
  await page.close();
};
