import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { session } from "../../../apps/console/core/state.js";
import { agentVersion, online, readyCount, poolSummary } from "../../../apps/console/core/computers.js";
import { pairing } from "../../../apps/console/features/computers/pairing.js";

const version = readFileSync("VERSION", "utf8").trim();
globalThis.location = new URL("https://relaydesk.example.com");
const agent = { id: 1, name: "<sample>", online: true, enabled: true, compatible: true, agent_version: version };
assert.equal(agentVersion(agent), "v" + version + " · Compatible");
assert.match(agentVersion({ ...agent, compatible: false }), /Incompatible/);
assert.equal(agentVersion({}), "Version unknown");
for (const power of [[], [{ agent_id: 1, status: "running" }]]) {
  session.state = { power };
  for (const [availability, label] of Object.entries({
    locked: "Desktop locked", unavailable: "Agent unavailable", no_apps: "No apps allowed",
    app_missing: "App missing", ready: "Available",
  })) {
    const current = { ...agent, availability };
    assert.equal(online(current), label);
    assert.equal(online({ ...current, busy: true }), "Busy");
    assert.equal(online({ ...current, enabled: false }), "Disabled");
    assert.equal(online({ ...current, online: false }), "Offline");
    assert.equal(online({ ...current, compatible: false }), "Update required");
  }
}
session.state = { power: [{ agent_id: 1, phase: "stopping" }] };
assert.equal(online({ ...agent, availability: "ready" }), "Stopping");

for (const phase of ["waiting", "failed", "timeout", "offline"]) {
  session.state = { power: [{ agent_id: 1, phase }] };
  assert.equal(readyCount([{ ...agent, availability: "ready" }]), 1);
  assert.equal(readyCount([{ ...agent, availability: "locked" }]), 0);
  assert.equal(readyCount([{ ...agent, online: false }]), 0);
}
session.state = { power: [] };
const pool = [agent, { ...agent, id: 2, busy: true }, { ...agent, id: 3, availability: "locked" },
  { ...agent, id: 4, compatible: false }, { ...agent, id: 5, online: false }];
assert.equal(poolSummary(pool), "1/5 ready · 4 online");
assert.equal(readyCount(pool, { restricted_agent_ids: [1] }), 0);
const legacy = { app_paths: { linux: ["/bin/editor"] } };
for (const [mode, path_filter, approved_apps, expected] of [
  ["desktop", false, [], 0], ["desktop", true, [], 1], ["full", true, [], 0],
  ["managed", false, [], 0], ["managed", false, ["/bin/editor"], 1],
]) {
  const current = { ...agent, platform: "linux", poll_mode: mode, path_filter, approved_apps };
  assert.equal(readyCount([current], legacy), expected);
  assert.equal(readyCount([{ ...current, platform: "windows" }], legacy), 0);
}

for (const platform of ["windows", "macos", "linux"]) {
  const guide = pairing({ ...agent, platform });
  for (const text of ["Verify and save", "App access", "Start agent", "Selected apps",
    "Full desktop access", "--managed-apps --list-desktop-apps", "--allow-app", "--desktop",
    "--url https://relaydesk.example.com", "--token-file", "&lt;sample&gt;"])
    assert.ok(guide.includes(text), text);
  assert.equal(guide.includes("chmod 600"), platform !== "windows");
  assert.equal(guide.includes("X11"), platform === "linux");
  assert.ok(!guide.includes("<sample>"));
}
console.log("Checked agent status, version and setup across all three desktop platforms");
