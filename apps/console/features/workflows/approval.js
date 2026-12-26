import { session } from "../../core/state.js";
import { esc, icon, tile, note } from "../../components/markup.js";
import { routeCheck } from "../../components/approval.js";

const directory = () => session.state.approval_directory || [];
const label = (key) =>
  directory().find((p) => p.key === key)?.name || "Unavailable";
const names = (keys) => keys.map(label).join(", ");
const delay = (g) =>
  "No decision after " + g.minutes + (g.minutes === 1 ? " minute" : " minutes");

export function approvalError(g) {
  if (!g) return "";
  if (!g.action.trim() || !g.instructions.trim())
    return "Enter the proposed action and instructions.";
  if (!g.reviewers.length) return "Choose at least one reviewer.";
  const more = g.on_timeout === "escalate";
  if (
    more &&
    (!g.recipients.length || g.recipients.some((k) => g.reviewers.includes(k)))
  )
    return "Choose different escalation recipients.";
  if (
    [g.minutes, ...(more ? [g.final_minutes] : [])].some(
      (v) => !Number.isInteger(v) || v < 1 || v > 1440,
    )
  )
    return "Enter a whole number of minutes from 1 to 1440.";
  if (
    [...g.reviewers, ...g.recipients, ...g.escalators].some(
      (k) => !directory().some((p) => p.key === k),
    )
  )
    return "Remove unavailable reviewers.";
  return "";
}

export function approvalGraph(g, mode, result) {
  const escalates = g.on_timeout === "escalate";
  const lane = (kind, symbol, title, action, detail, end, info) =>
    `<div class="lane ${kind}">
      <button class="route" data-path="${kind}">${icon(symbol)}${esc(title)}</button>
      <div class="connector"></div>
      <button class="node" data-path="${kind}">${tile(symbol)}<strong>${esc(action)}</strong><span class="sub">${esc(detail)}</span></button>
      <div class="connector"></div>
      <button class="node end" data-path="${kind === "ok" ? "completion" : kind}"><strong>${esc(end)}</strong><span class="sub">${esc(info)}</span></button></div>`;
  return `<button class="node ${mode === "approval" ? "selected" : ""}" data-path="gate" aria-pressed="${mode === "approval"}">
    ${tile("shield-check")}<span><strong class="step-title">Required approval</strong>
    <span class="sub">${esc(names(g.reviewers) || "Choose reviewers")} · ${g.minutes} min</span></span>${icon("chevron-right")}</button>
    <div class="paths">
    ${lane("ok", "check", "Approved", g.action, g.mode === "simulate" ? "Simulation only" : "Computer Use", "Completion", result ? "Result review" : "Automatic")}
    ${lane("wait", "clock", delay(g), escalates ? "Escalate once" : "Close request", escalates ? names(g.recipients) : "Approval expired", escalates ? "Final review · " + g.final_minutes + " min" : "Stop run", escalates ? "Then stop if unanswered" : "No action executed")}
    ${lane("stop", "x", "Rejected", "Block action", g.notify ? "Notify requester" : "Record reason", "Stop run", "Rejected")}</div>`;
}

function picker(g, field, title) {
  const keys = new Set([...directory().map((p) => p.key), ...g[field]]);
  const expanded = field === "reviewers" && keys.size <= 4;
  return `<details${expanded ? " open" : ""}><summary><b>${title}</b><small>${esc(names(g[field]) || "Select people or groups")}</small></summary>
    ${[...keys].map((key) => {
      const group = key.startsWith("group:");
      const person = directory().find(p => p.key === key);
      const you = session.state.approval_keys?.includes(key);
      return `<label class="opt"><span class="avatar">${group ? icon("users") : esc(label(key).slice(0, 2).toUpperCase())}</span>
        <span>${esc(label(key))}<small>${group ? "Group" : "Person"}${you ? " · You" : ""}${person?.available === false ? " · No active members" : ""}</small></span>
        <input type="checkbox" data-principal="${field}" value="${esc(key)}" ${g[field].includes(key) ? "checked" : ""}></label>`;
    }).join("") || note("No eligible workspace reviewers.")}</details>`;
}

export function approvalPanel(g) {
  return `<div class="gate-panel">
    <small>After preparation</small><h2>Required approval</h2>
    ${picker(g, "reviewers", "Who can approve")}
    <div id="approval-route" aria-live="polite">${routeCheck(g).html}</div>
    <label>Time to approve (minutes)<input id="gate-minutes" data-rule="minutes" type="number" min="1" max="1440" value="${g.minutes}"></label>
    <div class="outcome ok" id="gate-ok"><div class="title">${icon("check")}Approved</div>
    <label>Action name<input id="gate-action" data-rule="action" maxlength="100" value="${esc(g.action)}"></label>
    <label>Execution<select id="gate-mode" data-rule="mode"><option value="simulate">Simulation only</option><option value="desktop" ${g.mode === "desktop" ? "selected" : ""}>New desktop session</option></select></label>
    <label>${g.mode === "desktop" ? "Approved instructions" : "Simulated action details"}<textarea rows="3" maxlength="4000" id="gate-instructions" data-rule="instructions">${esc(g.instructions)}</textarea></label>
    <small>${g.mode === "desktop" ? "Authorizes the next task on the same computer, not individual clicks." : "Records a simulated receipt. No external submission."} Earlier steps run before approval. Restrict their access.</small></div>
    <div class="outcome wait" id="gate-wait"><div class="title">${icon("clock")}<span id="gate-delay">${delay(g)}</span></div>
    <select aria-label="On timeout" id="gate-timeout" data-rule="on_timeout"><option value="stop">Stop run</option><option value="escalate" ${g.on_timeout === "escalate" ? "selected" : ""}>Escalate once</option></select>
    ${
      g.on_timeout === "escalate"
        ? picker(g, "recipients", "Escalate to") +
          `<label>Final review (minutes)<input id="gate-final" type="number" data-rule="final_minutes" min="1" max="1440" value="${g.final_minutes}"></label>` +
          picker(g, "escalators", "Who can escalate early") +
          "<small>Leave empty for automatic escalation only.</small>"
        : ""
    }</div>
    <div class="outcome stop" id="gate-stop"><div class="title">${icon("x")}Rejected</div>
    <select aria-label="On rejection" id="gate-reject" data-rule="notify"><option value="yes">Stop and notify requester</option><option value="no" ${g.notify ? "" : "selected"}>Stop run</option></select></div>
    <button id="delete-gate" class="danger">Remove approval and action</button></div>`;
}

export function bindApproval(root, editor, show, update) {
  const { data } = editor,
    n = data.plan.steps.length;
  const open = () => show(n + 1, "approval");
  root.addEventListener("click", (e) => {
    const button = e.target.closest("[data-path]");
    if (!button) return;
    const path = button.dataset.path;
    if (path === "completion") return show(n + 1);
    open();
    const area = document.getElementById("gate-" + path);
    if (area) {
      area.classList.add("focus");
      area.scrollIntoView({ block: "nearest" });
    }
  });
  const add = root.querySelector("#add-gate");
  if (add)
    add.onclick = () => {
      data.approval = {
        mode: "simulate",
        action: "New action",
        instructions: "",
        minutes: 14,
        reviewers: [],
        on_timeout: "stop",
        recipients: [],
        escalators: [],
        final_minutes: 15,
        notify: true,
      };
      update();
      open();
    };
  const remove = root.querySelector("#delete-gate");
  if (remove)
    remove.onclick = () => {
      if (!window.confirm("Remove both the approval and its protected action?"))
        return;
      data.approval = null;
      update();
      show(n + 1);
    };
  const g = data.approval;
  if (!g) return;
  root.querySelector(".gate-panel")?.addEventListener("input", (e) => {
    const el = e.target,
      field = el.dataset.principal;
    if (field)
      g[field] = Array.from(
        el.closest("details").querySelectorAll(":checked"),
        (i) => i.value,
      );
    else if (el.dataset.rule)
      g[el.dataset.rule] =
        el.type === "number"
          ? Number(el.value)
          : el.dataset.rule === "notify"
            ? el.value === "yes"
            : el.value;
    else return;
    if (g.on_timeout === "stop") g.recipients = g.escalators = [];
    update();
    if (el.tagName === "SELECT") return open();
    if (field)
      el.closest("details").querySelector("small").textContent =
        names(g[field]) || "Select people or groups";
    root.querySelector("#gate-delay").textContent = delay(g);
    if (field || el.dataset.rule === "minutes")
      root.querySelector("#approval-route").innerHTML = routeCheck(g).html;
    root.querySelector(".gate-flow").innerHTML = approvalGraph(
      g,
      editor.mode,
      data.require_approval,
    );
    lucide.createIcons();
  });
}
