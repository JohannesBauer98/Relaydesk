import { session, view } from "../../core/state.js";
import { api } from "../../core/api.js";
import { check, esc, icon, link, note } from "../../components/markup.js";
import { reviewHelp } from "../../core/navigation.js";
import { modal } from "../../components/modal.js";
import { done } from "../../commands.js";
import { appSummary, appName } from "./applications.js";
import { poolSummary } from "../../core/computers.js";
import { poolOptions, runLimits } from "./editor.js";
import { emailForm, scheduleForm, showHook } from "./forms.js";

export function newDraft() {
  const agents = session.state.agents.filter(a => a.enabled);
  return {
    creating: true, editable: true, mode: "step", dirty: false,
    data: {
      name: "", timeout: 180, max_steps: 30, loop_detection: 3, require_approval: false,
      agent_ids: agents.length === 1 ? [agents[0].id] : [],
      plan: { steps: [{ name: "", instructions: "" }], result: "" },
    },
  };
}

export function creationBar({ data, saving }) {
  return `<div class="toolbar creation" ${saving ? "inert" : ""}>
    <label>Workflow name<input id="workflow-name" required maxlength="100" placeholder="Enter workflow name" value="${esc(data.name)}"></label>
    <div class="buttons"><button id="cancel-workflow">Cancel</button>
    <button class="primary" id="save-workflow">Create workflow</button></div></div>`;
}

export function accessLabel(machines) {
  if (machines.length !== 1) return machines.length ? "Per computer" : "No computers";
  const [a] = machines;
  if (a.poll_mode === "full") return "Full desktop access";
  if (a.poll_mode !== "managed") return a.poll_mode === "desktop" ? "Local settings" : "Not reported";
  const apps = a.approved_apps || [];
  return apps.length === 1 ? appName(apps[0]) + " only" : apps.length ? apps.length + " selected apps" : "No apps allowed";
}

export function editableSettings(data, machines, creating) {
  return `${runLimits(data)}
    <hr>
    <fieldset><legend>Computer pool</legend><p id="targetHelp">${poolSummary(machines, data)}</p>
    <div id="pool">${poolOptions(data) || "Register an enabled computer first."}</div></fieldset>
    <fieldset id="app-policy"><legend>${icon("shield-check")} Desktop permissions</legend>
      ${appSummary(data, machines)}</fieldset>
    ${creating ? "" : link("agents", "Manage computers", "arrow-right")}
    ${check("require_approval", "Request admin approval of the result", data.require_approval)}
    ${note(reviewHelp)}`;
}

export function bindTriggers(root, data, apply) {
  for (const button of root.querySelectorAll("[data-trigger]")) {
    const kind = button.dataset.trigger;
    button.onclick = () => {
      const set = value => apply({ [kind]: value });
      if (button.hasAttribute("data-remove")) return set(null);
      if (kind === "schedule") return scheduleForm(data, set);
      if (kind === "email") return emailForm(data, set);
      set({ enabled: true });
    };
  }
}

// Trigger endpoints require a persisted ID. Never retry a successful creation
// when a subsequent trigger request fails.
export async function createWorkflow(editor, payload) {
  const { id } = await api("/workflows", payload);
  const errors = [];
  let secret;
  for (const kind of ["schedule", "email", "webhook"]) {
    if (view.editor !== editor) return;
    if (!editor.data[kind]) continue;
    try {
      const response = await api(`/workflows/${id}/${kind}`, editor.data[kind]);
      if (kind === "webhook") secret = response.secret;
    } catch (error) {
      errors.push(kind + ": " + error.message);
    }
  }
  if (view.editor !== editor) return;
  editor.dirty = false;
  const warning = errors.length ? note("Check these triggers before relying on them. " + errors.join(". ")) : "";
  if (secret || warning) {
    const epoch = session.epoch;
    window.addEventListener("hashchange", () => {
      if (epoch !== session.epoch || location.hash !== "#workflows/" + id) return;
      if (secret) showHook(id, secret, warning);
      else modal("Workflow created with trigger errors", warning);
    }, { once: true });
  }
  done("Workflow created", "workflows/" + id);
}
