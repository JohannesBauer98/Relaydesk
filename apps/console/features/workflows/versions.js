import { api } from "../../core/api.js";
import { view } from "../../core/state.js";
import { fmt } from "../../core/selectors.js";
import { esc, icon, tag, note } from "../../components/markup.js";
import { titlebar } from "../../components/list.js";
import { closeModal, form, modal, toast } from "../../components/modal.js";

const endpoint = id => "/workflows/" + id + "/versions";
const byline = v => esc(v.actor) + " · " + fmt(v.created_at);
const button = (key, label, symbol, primary = false) =>
  `<button type="button" data-version-action="${key}" class="${primary ? "primary" : ""}">${icon(symbol)}${esc(label)}</button>`;

export function historyPanel(editor) {
  const { history, restored, version } = editor;
  if (!history) return note("Loading version history…");
  const success = restored && version === restored.version
    ? `<div class="version-success" role="status">${icon("circle-check")}<div><strong>Version ${restored.from} restored as v${version}</strong>
      <p>The workflow is paused. Review the restored steps before resuming.</p></div></div>` : "";
  const visible = history.rows.slice(0, history.count);
  return `<section class="versions">${success}
    <div class="between"><h2>Version history</h2>${tag(version + (version === 1 ? " version" : " versions"))}</div>
    <p>Each save with changes creates a version. Compare an earlier version with the current one.</p>
    <ol>${visible.map((v, i) => `<li class="version-entry">
      <div><div class="flex"><strong>Version ${v.version}</strong>${i ? "" : tag("Current","purple")}
      ${v.restored_from ? tag("Restored from v" + v.restored_from) : ""}</div>
      <p>${esc(v.comment || (v.version === 1 ? "Created workflow" : "Updated workflow"))}</p>
      <small>${byline(v)}</small></div>
      ${i ? button("compare:" + v.version, "Compare", "git-compare", i === 1) : button("view","View","file-text")}
    </li>`).join("")}</ol>
    ${visible.at(-1)?.version > 1 ? button("older","Show older versions","chevron-down") : ""}</section>`;
}

function fields(definition) {
  const d = definition;
  const rows = new Map([["Workflow name", d.name]]);
  d.plan.steps.forEach((s, i) => {
    rows.set("Step " + (i + 1), s.name + "\n" + s.instructions);
  });
  rows.set("Expected result", d.plan.result || "");
  rows.set("Timeout", d.timeout + " seconds");
  rows.set("Max steps per run", String(d.max_steps));
  rows.set("Loop detection", d.loop_detection ? d.loop_detection + " cycles" : "Off");
  rows.set("Result review", d.require_approval ? "Admin approval" : "Automatic");
  for (const [key, value] of Object.entries(d.approval || {})) {
    rows.set("Required approval · " + key.replaceAll("_"," "), Array.isArray(value) ? value.join(", ") : String(value));
  }
  return rows;
}

// Mark the changed span only. Compare before escaping and never render user HTML.
function highlight(value, other) {
  if (value === undefined) return "<small>Not present</small>";
  if (value === other) return esc(value) || "<small>Empty</small>";
  if (!value) return "<small>Empty</small>";
  const a = value.split(/(\s+)/), b = (other || "").split(/(\s+)/);
  let start = 0, end = 0;
  while (start < a.length && a[start] === b[start]) start++;
  while (end < Math.min(a.length,b.length) - start && a.at(-1-end) === b.at(-1-end)) end++;
  return esc(a.slice(0,start).join("")) + "<mark>" + esc(a.slice(start,a.length-end).join("")) +
    "</mark>" + esc(a.slice(a.length-end).join(""));
}

function differences(left,right) {
  const a = fields(left.definition), b = fields(right.definition);
  const changed = [], same = [];
  let steps = 0;
  for (const key of new Set([...a.keys(),...b.keys()])) {
    const x = a.get(key), y = b.get(key);
    const step = key.startsWith("Step ");
    if (step && x !== y) steps++;
    const title = step && x && y && x.split("\n")[0] === y.split("\n")[0]
      ? key + " · " + x.split("\n")[0] : key;
    const value = s => title === key ? s : s.slice(s.indexOf("\n")+1);
    const symbol = step ? "mouse-pointer-2" : key === "Timeout" ? "timer" : "settings-2";
    (x === y ? same : changed).push(`<div class="version-field">${icon(symbol)}${esc(title)}</div>
      <div class="version-pair"><div>${highlight(value(x),value(y))}</div><div>${highlight(value(y),value(x))}</div></div>`);
  }
  return { changed, same, steps };
}

export function comparison(editor) {
  const { left, right } = editor.comparison;
  const { changed, same } = differences(left,right);
  const current = editor.version;
  const canRestore = left.version === current && right.version < current && right.definition.kind === "computer";
  const column = (v, side) => `<div><div class="flex">
    <select aria-label="${side} version" data-side="${side}">${editor.history.rows.map(row =>
      `<option value="${row.version}" ${row.version === v.version ? "selected" : ""}>Version ${row.version}</option>`).join("")}</select>
    ${v.version === current ? tag("Current") : side === "Right" && canRestore ? tag("Restore target","purple") : ""}</div><small>${byline(v)}</small></div>`;
  return titlebar(editor.data.name, "Workflow #" + view.id + " · Version comparison",
    button("back","Back to history","arrow-left") +
    (canRestore ? button("restore","Restore v" + right.version + "…","rotate-ccw",true) : "")) +
    `<section class="version-compare versions">
      <div class="between"><h2>Compare versions</h2>${tag(changed.length + (changed.length === 1 ? " change" : " changes"),"purple")}</div>
      <p>${canRestore ? "Restoring v" + right.version + " would replace the highlighted values on the left." :
        "To restore, select the current version on the left and an earlier supported version on the right."}</p>
      <div class="version-grid"><div class="version-pair version-head">${column(left,"Left")}${column(right,"Right")}</div>
        ${changed.join("") || note("No differences in restorable fields.")}</div>
      ${same.length ? `<details><summary>Unchanged settings and steps (${same.length})</summary>${same.join("")}</details>` : ""}
      <p class="version-info">${icon("info")}Computer assignments, triggers, credentials and access permissions stay as configured.</p>
      ${JSON.stringify(left.definition.agent_ids) !== JSON.stringify(right.definition.agent_ids) ?
        note("Recorded computer IDs differ. Left: " + left.definition.agent_ids.join(", ") + ". Right: " + right.definition.agent_ids.join(", ") + ".") : ""}
    </section>`;
}

async function confirmRestore(editor, id) {
  const { left, right } = editor.comparison;
  const path = endpoint(id) + "/" + right.version;
  const check = await api(path);
  if (editor !== view.editor || editor.comparison?.right !== right) return;
  if (check.busy) return toast("Finish or cancel queued runs, active runs and pending action approvals first.");
  const next = left.version + 1;
  const {changed, steps} = differences(left,right);
  const settings = changed.length - steps;
  const summary = [steps && steps + (steps === 1 ? " step" : " steps"),
    settings && settings + (settings === 1 ? " setting" : " settings")].filter(Boolean).join(" and ");
  form("Restore version " + right.version + "?",
    `<p>Relaydesk will save a copy of v${right.version} as version ${next}. Version ${left.version} will remain available in the history.</p>
    <dl class="version-facts"><dt>Workflow</dt><dd>${esc(editor.data.name)}</dd>
    <dt>Changes</dt><dd>${summary || "No restorable differences"}</dd>
    <dt>Run check</dt><dd>No active or queued runs</dd></dl>
    <div class="version-warning">${icon("pause")}<div><strong>The workflow will be paused</strong>
    <p>New runs will stay blocked until you resume the workflow. Past runs and their results will stay intact.</p></div></div>
    <label>Reason for restore<textarea name="reason" required maxlength="500" rows="2"></textarea></label>
    <small>Saved in the version history and audit log.</small>`,
    "Restore as v" + next, async ({reason}) => {
      if (!reason.trim()) throw new Error("Enter a reason.");
      if (view.editor !== editor) throw new Error("Workflow changed. Reopen version history.");
      const restored = await api(path + "/restore", {reason, expected_version:left.version});
      closeModal();
      if (view.editor === editor) {
        editor.restored = {version:restored.version, from:right.version};
        editor.comparison = null;
      }
      window.dispatchEvent(new Event("relaydesk:refresh"));
    });
}

export function bindVersions(editor, render) {
  const id = view.id, path = endpoint(id);
  async function load(action, side) {
    if (editor.pendingVersion || editor.dirty || editor.saving) return;
    editor.pendingVersion = true;
    try {
      if (action === "history" || action === "older") {
        const h = editor.history || {rows:[],count:0};
        if (h.rows.length <= h.count) {
          const cursor = h.rows.at(-1)?.version;
          const page = await api(path + (cursor ? "?before=" + cursor : ""));
          if (editor !== view.editor || editor.dirty) return;
          if (page.current !== editor.version) throw new Error("Workflow changed. Refresh and retry.");
          h.rows.push(...page.versions);
        }
        h.count = action === "older" ? h.count + 5 : 5;
        editor.history = h;
        editor.mode = "history";
      } else if (action === "back") editor.comparison = null;
      else if (action === "restore") return await confirmRestore(editor,id);
      else if (action === "view") {
        const v = await api(path + "/" + editor.version);
        if (editor === view.editor) modal("Version " + v.version,
          [...fields(v.definition)].map(([key,value]) => `<h3>${esc(key)}</h3><pre>${esc(value || "Empty")}</pre>`).join(""));
        return;
      } else {
        const target = Number(action.split(":")[1]);
        const pair = side ? editor.comparison : null;
        const ids = [side === "Left" ? target : pair?.left.version || editor.version,
          side === "Left" ? pair.right.version : target];
        const [left,right] = await Promise.all(ids.map(n => api(path + "/" + n)));
        if (editor.mode !== "history" || editor.dirty) return;
        editor.comparison = {left,right};
      }
      if (editor === view.editor) {
        render();
        if (innerWidth <= 675) document.querySelector(".versions")?.scrollIntoView();
      }
    } catch (error) {
      toast(error.message);
    } finally {
      editor.pendingVersion = false;
    }
  }
  document.querySelectorAll("[data-version-action]").forEach(b => {
    b.onclick = () => load(b.dataset.versionAction);
  });
  document.querySelectorAll("[data-side]").forEach(s => {
    s.onchange = () => {
      const chosen = s.value;
      // Keep the label aligned with the visible snapshot until both reads succeed.
      s.value = editor.comparison[s.dataset.side.toLowerCase()].version;
      void load("compare:" + chosen, s.dataset.side);
    };
  });
  const tab = document.querySelector("#version-tab");
  if (tab) tab.onclick = () => load("history");
  if (editor.mode === "history" && !editor.history) void load("history");
}
