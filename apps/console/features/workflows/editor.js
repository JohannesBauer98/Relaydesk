import { session } from "../../core/state.js";
import { esc } from "../../components/markup.js";
import { platforms } from "../../core/navigation.js";
import { joined } from "../../components/list.js";
import { online } from "../../core/computers.js";

export function actionCount(steps, approval) {
  const count = (steps?.length || 1) + (approval ? 1 + (approval.steps?.length || 0) : 0);
  return count + (count === 1 ? " action" : " actions");
}

export function runSummary({ timeout, max_steps, loop_detection, require_approval }, showLimits = true) {
  const rows = [];
  if (showLimits) {
    const cycles = loop_detection === 1 ? "1 cycle" : loop_detection + " cycles";
    rows.push(
      ["Timeout", timeout + " seconds"],
      ["Max steps per run", String(max_steps ?? "—")],
      ["Loop detection", loop_detection == null ? "—" : loop_detection === 0 ? "Off" : cycles],
    );
  }
  rows.push(["Result review", require_approval ? "Required" : "Automatic"]);
  return rows;
}

export function runLimits(data) {
  return `<h3 class="run-limits">Run limits</h3>
    <label>Timeout in seconds<input id="duration" type="number" min="30" max="1800" value="${esc(data.timeout)}" required></label>
    <label>Max steps per run<input id="max-steps" type="number" min="1" max="200" value="${esc(data.max_steps)}" required></label>
    <label>Loop detection<input id="loop-detection" type="number" min="0" max="200" value="${esc(data.loop_detection)}" aria-describedby="loop-help" required></label>
    <small id="loop-help">Stop after this many consecutive cycles of the same actions and screens. Set to 0 to disable.</small>`;
}

const poolLabel = (a, f) => joined([platforms[a.platform], online(a, f)]);

export function poolOptions(f) {
  const presets = session.state.access?.computer_pools || [];
  const picker = presets.length ? `<label>Apply saved pool<select data-preset><option value="">Choose computers</option>${presets.map(p => `<option value="${p.id}">${esc(p.name)}</option>`).join("")}</select></label>` : "";
  return picker + session.state.agents.filter(a => a.enabled).map(a =>
    `<label class="check"><input type="checkbox" name="agent" value="${a.id}" ${f.agent_ids.includes(a.id) ? "checked" : ""}><span>${esc(a.name)}<small>${esc(poolLabel(a, f))}</small></span></label>`
  ).join("");
}
