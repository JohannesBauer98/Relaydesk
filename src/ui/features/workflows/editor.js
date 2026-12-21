import { session } from "../../core/state.js";
import { find } from "../../core/selectors.js";
import { form, modal } from "../../components/modal.js";
import { btn, check, esc, icon, nameInput, note, select } from "../../components/markup.js";
import { appDialog, appGroup, appName, pathExamples } from "./applications.js";
import { platforms, reviewHelp } from "../../core/navigation.js";
import { $, dlg } from "../../components/dom.js";
import { api } from "../../core/api.js";
import { done } from "../../commands.js";
import { joined } from "../../components/list.js";
import { online } from "../../core/computers.js";

function flowForm(f, apply) {
  if (!session.state.agents.some(a => a.enabled)) {
    modal("Set up your workspace", note("Register an enabled computer first."),
      btn("agent", "Add computer", "plus", "primary"));
    return;
  }
  const apps = Object.fromEntries(Object.keys(pathExamples).map(os =>
    [os, [...(f?.app_paths?.[os] ?? [])]],
  ));
  const body =
    '<div class="flow-layout"><div>' +
    nameInput("Workflow name", "Research public documentation") +
    (f ? "" : `<label>First step<input name="step" required maxlength="100" placeholder="Read the document title"></label>
      <label>Instructions<textarea name="instructions" required maxlength="4000" placeholder="Describe what the computer should do"></textarea></label>
      <small>Add more steps in the workflow editor.</small>`) +
    `<fieldset><legend>Computer pool</legend><p id="targetHelp"></p><div id="pool"></div></fieldset>
 <label>Timeout in seconds<input name="timeout" type="number" min="30" max="1800" value="${f?.timeout ?? 180}" required></label>` +
    check(
      "require_approval",
      "Request admin approval of the result",
      f?.require_approval,
    ) +
    note(
      reviewHelp +
        (f
          ? " Existing triggers stay connected."
          : " Add triggers after creating the workflow."),
    ) + `</div>
    <fieldset id="app-policy">
      <legend>${icon("shield-check")} App access</legend>
      ${select("access", "Permission level", [
        ["paths", "Only listed desktop apps"],
        ["local", "Use worker settings"],
      ], f && !f.app_paths ? "local" : "paths")}
      <div id="allowed-apps">
        <p>Each computer must also allow these apps locally. Only the selected window is captured.</p>
        <div id="app-groups"></div>
      </div>
      <p id="local-access">Full desktop workers control the entire desktop and send full-screen screenshots. Managed workers skip these jobs.</p>
    </fieldset></div>`;
  form(
    f ? "Workflow settings" : "New workflow",
    body,
    apply ? "Apply settings" : "Create workflow",
    async (d, fields) => {
      const agent_ids = fields.getAll("agent").map(Number);
      if (!agent_ids.length) throw new Error("Select at least one computer.");
      const app_paths = d.access === "paths" ? {} : null;
      if (app_paths) {
        for (const os of selectedPlatforms()) {
          if (!apps[os].length) {
            dlg.querySelector(`[data-os="${os}"] [data-add]`).focus();
            throw new Error(`Add at least one app for ${platforms[os]}.`);
          }
          app_paths[os] = apps[os];
        }
      }
      const settings = {
        name: d.name, agent_ids, app_paths,
        require_approval: !!d.require_approval,
        timeout: Number(d.timeout),
      };
      if (apply) return apply(settings);
      const w = await api("/workflows", {
        ...settings, plan: { steps: [{ name: d.step, instructions: d.instructions }] },
      });
      done("Workflow created", "workflows/" + w.id);
    },
  );
  if (f) dlg.querySelector("[name=name]").value = f.name;
  const agents = session.state.agents.filter((a) => a.enabled);
  $("#pool").innerHTML = agents.map((a) =>
    `<label class="check"><input type="checkbox" name="agent" value="${a.id}" ${(f ? f.agent_ids.includes(a.id) : agents.length === 1) ? "checked" : ""}><span>${esc(a.name)}<small>${esc(joined([platforms[a.platform], online(a)]))}</small></span></label>`
  ).join("");
  const access = dlg.querySelector("[name=access]");
  const selectedPlatforms = () => new Set(Array.from(
    dlg.querySelectorAll("[name=agent]:checked"),
    el => find("agents", Number(el.value)).platform,
  ));
  const groups = $("#app-groups");
  const refresh = () => {
    dlg.querySelector("form > [role=alert]").textContent = "";
    const selected = Array.from(dlg.querySelectorAll("[name=agent]:checked"),
      el => find("agents", Number(el.value)));
    groups.innerHTML = [...selectedPlatforms()].map(os => {
      const workers = selected.filter(a => a.platform === os && a.desktop_apps);
      const group = appGroup(os, apps[os], true);
      if (!workers.length) return group;
      const allowed = workers.filter(a => apps[os].every(path => a.approved_apps.includes(path)));
      const choices = [...new Set(allowed.flatMap(a => a.approved_apps))]
        .filter(path => !apps[os].includes(path));
      const hint = !allowed.length || !allowed.some(a => a.approved_apps.length)
        ? "No matching approvals on managed computers. Check Computers → Manage apps."
        : !allowed.some(a => a.online && a.desktop_readiness === "ready")
          ? "Managed desktops are offline, locked or missing permissions." : "";
      return group + `<div class="approved-choices" data-os="${os}">
        ${hint ? note(hint) : ""}
        ${choices.length && apps[os].length < 6 ? `<small>Approved on a selected computer</small>
          <div class="flex">${choices.map(path =>
            `<button type="button" data-pick="${esc(path)}" title="${esc(path)}">${icon("plus")}${esc(appName(path))}</button>`
          ).join("")}</div>` : ""}</div>`;
    }).join("")
      || "<small>Select a computer to add apps.</small>";
    lucide.createIcons();
  };
  groups.onclick = (event) => {
    const button = event.target.closest("button");
    if (!button) return;
    const os = button.closest("[data-os]").dataset.os;
    if (button.dataset.pick) {
      apps[os].push(button.dataset.pick);
      return refresh();
    }
    const { edit, remove, add } = button.dataset;
    appDialog(os, apps[os], add === undefined ? Number(edit ?? remove) : undefined, remove !== undefined, refresh);
  };
  const update = () => {
    const restricted = access.value === "paths";
    $("#allowed-apps").hidden = !restricted;
    $("#local-access").hidden = restricted;
    refresh();
    $("#targetHelp").textContent = "Select computers with access to the apps described in the workflow. One computer runs each job.";
  };
  $("#pool").onchange = access.onchange = update;
  update();
}

export { flowForm };
