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
  if (g.mode && g.mode !== "continue") return "Replace the old approval before saving.";
  const steps = g.steps || [];
  if (steps.some(s => !s.name.trim() || !s.instructions.trim()))
    return "Give each step after approval a name and instructions.";
  if ([g.instructions, ...steps.map(s => s.instructions)].join("\n\n").length > 4000)
    return "Limit instructions after approval to 4000 characters.";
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
  const cleanup = (kind) => {
    const timeout = kind === "wait";
    if (!(timeout ? g.close_on_timeout : g.close_on_rejection)) return "";
    return `<button class="node" data-path="${kind}" data-focus="close-${kind}">${tile("panel-top-close")}
      <strong>Close window</strong><span class="sub">${timeout && escalates ? "After final timeout" : "If unchanged"}</span></button>
      <div class="connector"></div>`;
  };
  const lane = (kind, symbol, title, action, detail, end, info) =>
    `<div class="lane ${kind}">
      <button class="route" data-path="${kind}">${icon(symbol)}${esc(title)}</button>
      <div class="connector"></div>
      <button class="node" data-path="${kind}">${tile(symbol)}<strong>${esc(action)}</strong><span class="sub">${esc(detail)}</span></button>
      <div class="connector"></div>
      ${kind === "ok" ? (g.steps || []).map((s, i) =>
        `<button class="node" data-path="ok" data-focus="next-name-${i}">${tile("mouse-pointer-2")}<strong>${esc(s.name || "Untitled step")}</strong><span class="sub">Computer Use</span></button><div class="connector"></div>`).join("") : cleanup(kind)}
      <button class="node end" data-path="${kind === "ok" ? "completion" : kind}"><strong>${esc(end)}</strong><span class="sub">${esc(info)}</span></button></div>`;
  return `<button class="node ${mode === "approval" ? "selected" : ""}" data-path="gate" aria-pressed="${mode === "approval"}">
    ${tile("shield-check")}<span><strong class="step-title">Required approval</strong>
    <span class="sub">${esc(names(g.reviewers) || "Choose reviewers")} · ${g.minutes} min</span></span>${icon("chevron-right")}</button>
    <div class="paths">
    ${lane("ok", "check", "Approved", g.action, g.mode === "continue" ? "Same desktop" : "Review required", "Completion", result ? "Result review" : "Automatic")}
    ${lane("wait", "clock", delay(g), escalates ? "Escalate once" : "Close request", escalates ? names(g.recipients) + " · " + g.final_minutes + " min" : "Approval expired", "Stop run", escalates ? "If still unanswered" : "Approval expired")}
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
  const cleanup = (kind, field, label) => g.mode === "continue"
    ? `<label class="check"><input type="checkbox" id="close-${kind}" data-rule="${field}" ${g[field] ? "checked" : ""}>
        <span>${label}<small>Only if this run opened the window and the view is unchanged.</small></span></label>`
    : "";
  return `<div class="gate-panel">
    <small>After preparation</small><h2>Required approval</h2>
    ${picker(g, "reviewers", "Who can approve")}
    <div id="approval-route" aria-live="polite">${routeCheck(g).html}</div>
    <label>Time to approve (minutes)<input id="gate-minutes" data-rule="minutes" type="number" min="1" max="1440" value="${g.minutes}"></label>
    <div class="outcome ok" id="gate-ok"><div class="title">${icon("check")}Continue workflow</div>
    ${g.mode !== "continue" ? `<p>This older approval cannot run. Review the saved instructions and replace them with a live step.</p>
      ${note(g.instructions)}<button id="replace-gate">Set up continuation</button>` :
      `<small>The agent pauses in the current window. These steps run only after approval.</small>
      <label>Step name<input id="gate-action" data-rule="action" maxlength="100" value="${esc(g.action)}"></label>
      <label>Instructions<textarea rows="3" maxlength="4000" id="gate-instructions" data-rule="instructions">${esc(g.instructions)}</textarea></label>
      ${(g.steps || []).map((step, i) => `<div class="next-step">
        <div class="between"><b>Step ${i + 2}</b><button type="button" class="bare danger" data-remove-next="${i}" aria-label="Remove step ${i + 2}">${icon("trash-2")}</button></div>
        <label>Step name<input id="next-name-${i}" data-next="${i}" data-field="name" maxlength="100" value="${esc(step.name)}"></label>
        <label>Instructions<textarea id="next-instructions-${i}" data-next="${i}" data-field="instructions" maxlength="4000" rows="3">${esc(step.instructions)}</textarea></label>
      </div>`).join("")}
      ${g.steps?.length >= 99 ? "" : `<button type="button" id="add-next">${icon("plus")}Add step</button>`}`}
    </div>
    <div class="outcome wait" id="gate-wait"><div class="title">${icon("clock")}<span id="gate-delay">${delay(g)}</span></div>
    <select aria-label="On timeout" id="gate-timeout" data-rule="on_timeout"><option value="stop">Stop run</option><option value="escalate" ${g.on_timeout === "escalate" ? "selected" : ""}>Escalate once</option></select>
    ${
      g.on_timeout === "escalate"
        ? picker(g, "recipients", "Escalate to") +
          `<label>Final review (minutes)<input id="gate-final" type="number" data-rule="final_minutes" min="1" max="1440" value="${g.final_minutes}"></label>` +
          picker(g, "escalators", "Who can escalate early") +
          "<small>Leave empty for automatic escalation only.</small>"
        : ""
    }${cleanup("wait", "close_on_timeout", g.on_timeout === "escalate" ? "Close window after final timeout" : "Close window on timeout")}</div>
    <div class="outcome stop" id="gate-stop"><div class="title">${icon("x")}Rejected</div>
    <select aria-label="On rejection" id="gate-reject" data-rule="notify"><option value="yes">Stop and notify requester</option><option value="no" ${g.notify ? "" : "selected"}>Stop run</option></select>
    ${cleanup("stop", "close_on_rejection", "Close window on rejection")}</div>
    <button id="delete-gate" class="danger">Remove approval and following steps</button></div>`;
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
    if (button.dataset.focus) return document.getElementById(button.dataset.focus)?.focus();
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
        mode: "continue",
        steps: [],
        action: "Continue on the same desktop",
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
      if (!window.confirm("Remove this approval and every step after it?"))
        return;
      data.approval = null;
      update();
      show(n + 1);
    };
  const g = data.approval;
  if (!g) return;
  const refresh = (field) => {
    update();
    open();
    document.getElementById(field)?.focus();
  };
  root.querySelector("#replace-gate")?.addEventListener("click", () => {
    Object.assign(g, { mode: "continue", action: "", instructions: "", steps: [] });
    refresh("gate-action");
  });
  root.querySelector("#add-next")?.addEventListener("click", () => {
    (g.steps ??= []).push({ name: "", instructions: "" });
    refresh("next-name-" + (g.steps.length - 1));
  });
  root.querySelectorAll("[data-remove-next]").forEach(b => b.onclick = () => {
    g.steps.splice(Number(b.dataset.removeNext), 1);
    refresh("add-next");
  });
  root.querySelector(".gate-panel")?.addEventListener("input", (e) => {
    const el = e.target,
      field = el.dataset.principal;
    if (field)
      g[field] = Array.from(
        el.closest("details").querySelectorAll(":checked"),
        (i) => i.value,
      );
    else if (el.dataset.next !== undefined) g.steps[el.dataset.next][el.dataset.field] = el.value;
    else if (el.dataset.rule && el.type === "checkbox") g[el.dataset.rule] = el.checked;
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
    if (field || el.dataset.rule === "minutes" || el.type === "checkbox")
      root.querySelector("#approval-route").innerHTML = routeCheck(g).html;
    root.querySelector(".gate-flow").innerHTML = approvalGraph(
      g,
      editor.mode,
      data.require_approval,
    );
    lucide.createIcons();
  });
}
