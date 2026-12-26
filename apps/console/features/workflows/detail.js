import { approvalGraph, approvalPanel } from "./approval.js";
import { accessLabel, creationBar, editableSettings } from "./creation.js";
import { find } from "../../core/selectors.js";
import { triggerPanel, triggerSummary } from "./triggers.js";
import { btn, esc, icon, link, note, row, textBlock, tile } from "../../components/markup.js";
import { platforms, reviewHelp } from "../../core/navigation.js";
import { computerStatus, poolSummary, readyCount } from "../../core/computers.js";
import { appSummary } from "./applications.js";
import { session, view } from "../../core/state.js";
import { details, joined, list, titlebar } from "../../components/list.js";
import { admin } from "../../core/permissions.js";
import { launch } from "./launch.js";
import { comparison, historyPanel } from "./versions.js";
import { actionCount, runSummary } from "./editor.js";
import { draftFor } from "./steps.js";

function graph(f, { data, editable, mode }) {
  const { steps } = data.plan;
  const nodes = [
    ["Triggers", "zap", triggerSummary(f), "blue"],
    ...steps.map((s, i) => [s.name || (!f.id && !i ? "First step" : "Untitled step"), "mouse-pointer-2", `${i + 1} · Computer Use`, ""]),
    ...(data.approval ? [] : [["Completion", "shield-check", data.require_approval ? "Request approval" : "Automatic", "green"]]),
  ];
  return `<div class="canvas"><div class="between"><div class="over">Workflow</div>
    <small>${actionCount(steps, data.approval)}</small></div>` +
    nodes.map(([title, image, summary, color], i) => {
      const active = mode === "step" && view.step === i;
      const drag = editable && !color;
      const connector = editable && steps.length < 100
        ? `<div class="connector"><button data-insert="${i}" aria-label="Add step after ${esc(title)}">${icon("plus")}</button></div>`
        : '<div class="connector"></div>';
      return `<button class="node ${active ? "selected" : ""}" draggable="${drag}" aria-pressed="${active}">
        ${tile(image, color)}<span><strong class="step-title">${esc(title)}</strong>
        <span class="sub">${esc(summary)}</span></span>${icon(drag ? "grip-vertical" : "chevron-right")}</button>` +
        (i < nodes.length - 1 || data.approval ? connector : "");
    }).join("") +
    (data.approval ? `<div class="gate-flow">${approvalGraph(data.approval, mode, data.require_approval)}</div>`
      : editable && session.state.approval_directory ? `<button id="add-gate">${icon("shield-check")} Add required approval</button>` : "") + "</div>";
}

function settings({ data, editable, creating }, machines, full, flow) {
  const heading = full ? `<h2>Workflow settings</h2>
    <div class="workflow-summary between"><button id="show-triggers" class="bare">
      ${icon("zap")} Triggers ${icon("arrow-right")}</button><small>${esc(triggerSummary(flow))}</small></div>` : "";
  if (creating && full) return `${heading}${editableSettings(data, machines, true)}`;
  const summary = details([
    ["Computer pool", machines.map(a => a.name).join(", ") || "No computers"],
    ["Availability", poolSummary(machines, data)],
    ...(creating ? [] : [["Model", session.state.model || "Not set"]]),
    ...(full ? [["On failure", "Stop and report"]] : []),
    creating ? ["App access", accessLabel(machines), "access-label", "lock-keyhole"]
      : ["App access", data.app_paths ? "Agent and saved restrictions" : "Relaydesk Agent"],
    ...runSummary(data, !full || !editable),
  ]);
  if (!full) return `<div class="workflow-summary"><div class="between"><h3>Workflow settings</h3>
    <button id="show-settings" class="bare">${creating ? "Edit" : "View"} ${icon("arrow-right")}</button></div>${summary}</div>`;
  if (editable) return `${heading}
    <label>Workflow name<input id="settings-name" required maxlength="100" value="${esc(data.name)}"></label>
    ${summary}
    ${note("The model is configured for all workflows in Settings → OpenAI.")}
    ${editableSettings(data, machines, false)}`;
  return `${heading}${summary}
    <hr><h3>Computer pool</h3><p>One available agent claims each job.</p>
    ${machines.map(a => row("monitor", a.name, platforms[a.platform], computerStatus(a, data))).join("")}
    ${link("agents", "Manage computers", "arrow-right")}${appSummary(data, machines)}`;
}

function tool(id, label, image, disabled = false) {
  return `<button id="${id}" title="${label}" aria-label="${label}" ${disabled ? "disabled" : ""}>${icon(image)}</button>`;
}

function stepPanel(f, editor, machines) {
  const { editable, data } = editor;
  const { steps, result } = data.plan;
  const step = steps[view.step - 1];
  const title = step ? "Computer Use" : view.step ? "Completion" : "Triggers";
  const controls = editable && step && (!editor.creating || steps.length > 1) ? `<div class="flex">
    ${tool("up", "Move up", "arrow-up", view.step === 1)}
    ${tool("down", "Move down", "arrow-down", view.step === steps.length)}
    ${tool("remove", "Delete step", "trash-2", steps.length === 1)}</div>` : "";
  const heading = `<div class="between"><div><small>Step ${view.step + 1} of ${steps.length + 2}</small><h2>${title}</h2></div>${controls}</div>`;
  if (!view.step) return heading + triggerPanel(f);
  let body;
  if (step) {
    body = editable
      ? `<label>Step name<input id="step-name" placeholder="e.g. Read the document title" maxlength="100" value="${esc(step.name)}"></label>
         <label>Instructions<textarea id="instructions" rows="6" maxlength="4000" placeholder="Describe what the computer should do…">${esc(step.instructions)}</textarea></label>`
      : `<h3>${esc(step.name)}</h3>${textBlock(step.instructions)}`;
  } else {
    body = editable
      ? `<label>Expected result (optional)<textarea id="result" rows="4" maxlength="4000">${esc(result)}</textarea></label>
         <label class="check"><input id="review" type="checkbox" ${data.require_approval ? "checked" : ""}>Require a reviewer to approve the result</label>`
      : textBlock(result || "No result format specified.");
    body += note(reviewHelp);
  }
  return heading + body + settings(editor, machines, false);
}

function readOnlyWorkflow(f) {
  const machines = f.agent_ids.map(id => find("agents", id)).filter(Boolean);
  const title = titlebar(f.name, f.enabled ? "Active" : "Paused", launch(f));
  const pool = machines.map(a => row("monitor", a.name, platforms[a.platform], computerStatus(a, f)));
  return title + `<section class="run">
    <article><h2>Workflow settings</h2>${details([
      ...runSummary(f),
      ["Model", session.state.model || "Not set"],
    ])}${note("Only workspace administrators can view steps and trigger settings.")}</article>
    <article class="workflow-pool"><h2>Computer pool</h2><p>${poolSummary(machines, f)}</p>
      ${pool.length ? list(pool.join("")) : note("No computers assigned.")}${link("agents", "View computers", "arrow-right")}</article>
  </section>`;
}

function workflowWarning(editor, flow, machines) {
  if (editor.stale) return "This workflow changed elsewhere. Discard your draft to reload.";
  if (!editor.editable) return "Retired instructions. Create a new workflow to replace them.";
  if (!machines.length) return editor.creating
    ? "Select a computer in Workflow settings."
    : "No computers remain. Assign a computer before resuming.";
  if (editor.creating && machines.some(a => !a.enabled))
    return "Review disabled computers in Workflow settings.";
  if (!editor.creating && !flow.enabled)
    return editor.mode === "history" && editor.restored ? "" : "This workflow is paused.";
  if (!machines.some(a => a.enabled && a.online))
    return "No computers in this pool are online. Jobs may wait in the queue.";
  if (!readyCount(machines, editor.data))
    return "No computer is ready for this workflow. Jobs will wait in the queue.";
  return session.state.openai_configured ? "" : "This workspace needs an OpenAI API key.";
}

export function workflow(f) {
  if (!admin()) return readOnlyWorkflow(f);
  const editor = draftFor(f);
  if (editor.data.approval && editor.editable && location.hash !== view.lastRoute &&
      location.hash === "#workflows/" + f?.id + "/approval") {
    view.step = editor.data.plan.steps.length + 1;
    editor.mode = editor.selected = "approval";
  }
  const { editable, data, mode, dirty, saving } = editor;
  if (editor.creating) f = data;
  // Refresh availability without treating a poll as an edit to the draft.
  if (!editor.creating) data.restricted_agent_ids = f.restricted_agent_ids;
  const machines = data.agent_ids.map(k => find("agents", k)).filter(Boolean);
  const history = mode === "history";
  if (f.enabled) delete editor.restored;
  if (editor.comparison) return comparison(editor);
  const full = mode === "settings";
  const gate = data.approval;
  const summary = gate ? `<div class="workflow-summary"><h3>Required approval</h3><small>${gate.minutes} minutes · ${gate.on_timeout === "stop" ? "Stop run" : "Escalate once"}</small><button class="bare" data-path="gate">Edit step ${icon("arrow-right")}</button></div>` : "";
  const warn = workflowWarning(editor, f, machines);
  const controls = editable && !history ? `<button id="edit-text" ${saving ? "disabled" : ""}>${icon("align-left")} Edit as text</button>
    <button class="primary" id="save-workflow" ${dirty && !saving ? "" : "disabled"}>Save workflow</button>` : "";
  const actions = `<button class="bare danger" data-action="deleteFlow:${f.id}" aria-label="Delete workflow">${icon("trash-2")}</button>` +
    (machines.length ? btn("toggle:" + f.id, f.enabled ? "Pause" : history ? "Resume workflow" : "Resume", f.enabled ? "pause" : "play", history && !f.enabled ? "primary" : "") : "");
  return (editor.creating ? creationBar(editor) : titlebar(data.name, joined([`Workflow #${f.id}`, f.version && `v${f.version}`, f.enabled ? "Active" : "Paused", `${data.timeout}s timeout`, `${data.max_steps} steps max`].filter(Boolean)),
    (session.state.access ? btn("resourceAccess:" + f.id, "Resource access", "lock") : "") + actions + controls + (dirty ? "" : launch(f)))) +
    (warn ? `<div class="warning">${esc(warn)}</div>` : "") +
    `<div class="editor${history ? " with-history" : ""}" ${saving ? "inert" : ""}>${graph(f, history ? {...editor,editable:false} : editor)}
    <section class="panel">
      <div class="workflow-tabs">
        <button id="step-tab" aria-pressed="${!full && !history}">${icon("workflow")} Step</button>
        <button id="settings-tab" aria-pressed="${full}">${icon("settings-2")} Workflow settings</button>
        ${!editor.creating && f.version ? `<button id="version-tab" aria-pressed="${history}" ${dirty || saving ? "disabled" : ""}>${icon("history")}Version history</button>` : ""}
      </div>
      <div class="draft-status between" ${dirty ? "" : "hidden"}><small>Unsaved changes</small>
        <div class="flex">${editor.removed ? '<button id="undo">Undo deletion</button>' : ""}
        <button id="discard">Discard changes</button></div></div>
      ${!editor.creating && editable && !history ? `<label class="version-comment" ${dirty ? "" : "hidden"}>Change note (optional)<input id="version-comment" maxlength="500" value="${esc(editor.comment)}" placeholder="What changed?"></label>` : ""}
      ${history ? historyPanel(editor) : full ? settings(editor, machines, true, f) + summary : mode === "approval" && gate && editable ? approvalPanel(gate) : stepPanel(f, editor, machines)}
    </section></div>`;
}
