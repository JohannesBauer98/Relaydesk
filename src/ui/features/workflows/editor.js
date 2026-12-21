import { session } from "../../core/state.js";
import { find, retired } from "../../core/selectors.js";
import { form, modal } from "../../components/modal.js";
import { btn, check, esc, icon, nameInput, note, select } from "../../components/markup.js";
import { managedGroup, supportsApps } from "./managed.js";
import { appDialog, appGroup, appName, pathExamples } from "./applications.js";
import { platforms, reviewHelp } from "../../core/navigation.js";
import { $, dlg } from "../../components/dom.js";
import { api } from "../../core/api.js";
import { done } from "../../commands.js";
import { joined } from "../../components/list.js";
import { online } from "../../core/computers.js";

function flowForm(f) {
  const skills = session.state.skills.filter((s) => !retired(s));
  if (!skills.length || !session.state.agents.some((a) => a.enabled)) {
    const needComputer = !session.state.agents.some((a) => a.enabled);
    modal(
      "Set up your workspace",
      note("You need a skill and an enabled computer to create a workflow."),
      needComputer
        ? btn("agent", "Add computer", "plus", "primary")
        : btn("skill", "Create skill", "plus", "primary"),
    );
    return;
  }
  const apps = Object.fromEntries(Object.keys(pathExamples).map(os =>
    [os, [...(f?.app_paths?.[os] ?? [])]],
  ));
  const body =
    '<div class="flow-layout"><div>' +
    nameInput("Workflow name", "Research public documentation") +
    select(
      "skill_id",
      "Skill",
      skills.map((s) => [s.id, s.name]),
      f?.skill_id,
    ) +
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
      <legend>${icon("shield-check")} Workflow apps</legend>
      ${select("access", "Workflow access", [
        ["paths", "Only listed desktop apps"],
        ["local", "Use worker settings"],
      ], f && !f.app_paths ? "local" : "paths")}
      <div id="allowed-apps">
        <p>Choose the apps this workflow needs. Only the selected window is captured.</p>
        <div id="app-groups"></div>
      </div>
      <p id="local-access">Full desktop workers control the entire desktop and send full-screen screenshots. Managed workers skip these jobs.</p>
    </fieldset></div>`;
  form(
    f ? "Edit workflow" : "New workflow",
    body,
    f ? "Save changes" : "Create workflow",
    async (d, fields) => {
      const agent_ids = fields.getAll("agent").map(Number);
      if (!agent_ids.length) throw new Error("Select at least one computer.");
      const pool = selected();
      if (pool.length !== agent_ids.length) throw new Error("The computer pool changed. Review the selected computers.");
      if (onlyManaged(pool) && d.access === "local")
        throw new Error("Managed computers require an explicit app selection.");
      const app_paths = d.access === "paths" ? {} : null;
      if (app_paths) {
        for (const os of selectedPlatforms()) {
          if (!apps[os].length) {
            dlg.querySelector(`[data-os="${os}"] button`)?.focus();
            if (onlyManaged(pool.filter(a => a.platform === os)))
              throw new Error(`Select an allowed app for ${platforms[os]}.`);
            throw new Error(`Add at least one app for ${platforms[os]}.`);
          }
          const workers = pool.filter(a => a.platform === os);
          if (onlyManaged(workers) && !workers.some(a => supportsApps(a, apps[os])))
            throw new Error(`No selected ${platforms[os]} computer allows all required apps.`);
          app_paths[os] = apps[os];
        }
      }
      const w = await api(
        f ? "/workflows/" + f.id : "/workflows",
        {
          name: d.name,
          skill_id: Number(d.skill_id),
          agent_ids,
          app_paths,
          require_approval: !!d.require_approval,
          timeout: Number(d.timeout),
        },
        f ? "PUT" : "POST",
      );
      done(f ? "Workflow updated" : "Workflow created", "workflows/" + w.id);
    },
  );
  if (f) dlg.querySelector("[name=name]").value = f.name;
  const agents = session.state.agents.filter((a) => a.enabled);
  $("#pool").innerHTML = agents.map((a) =>
    `<label class="check"><input type="checkbox" name="agent" value="${a.id}" ${(f ? f.agent_ids.includes(a.id) : agents.length === 1) ? "checked" : ""}><span>${esc(a.name)}<small>${esc(joined([platforms[a.platform], ...(a.poll_mode === "managed" ? ["Managed apps"] : []), online(a)]))}</small></span></label>`
  ).join("");
  const access = dlg.querySelector("[name=access]");
  const selected = () => Array.from(dlg.querySelectorAll("[name=agent]:checked"),
    el => find("agents", Number(el.value))).filter(a => a?.enabled);
  const selectedPlatforms = () => new Set(selected().map(a => a.platform));
  const onlyManaged = pool => pool.length > 0 && pool.every(a => a.poll_mode === "managed");
  const groups = $("#app-groups");
  const searches = new Map();
  function filter(group, input) {
    searches.set(group.dataset.os, input.value);
    const query = input.value.toLowerCase().trim();
    const rows = [...group.querySelectorAll("[data-pick]")];
    for (const row of rows) row.hidden = !row.dataset.pick.toLowerCase().includes(query);
    group.querySelector(".no-results").hidden = rows.some(row => !row.hidden);
  }
  groups.oninput = e => filter(e.target.closest("[data-os]"), e.target);
  let snapshot;
  const signature = () => JSON.stringify(selected().map(a =>
    [a.id, a.name, a.platform, a.poll_mode, a.approved_apps, a.online, a.desktop_readiness]));
  const refresh = () => {
    snapshot = signature();
    dlg.querySelector("form > [role=alert]").textContent = "";
    const pool = selected();
    const managed = onlyManaged(pool);
    const restricted = access.value === "paths";
    access.closest("label").hidden = managed && restricted;
    $("#allowed-apps").hidden = !restricted;
    $("#local-access").hidden = restricted;
    $("#allowed-apps p").textContent = managed
      ? "Select up to six apps per platform from the local agent’s list. Only the selected window is captured."
      : "Choose the apps this workflow needs. Only the selected window is captured.";
    groups.innerHTML = [...selectedPlatforms()].map(os => {
      const workers = pool.filter(a => a.platform === os);
      if (onlyManaged(workers)) return managedGroup(os, apps[os], workers);
      const reported = workers.filter(a => a.poll_mode === "managed" && supportsApps(a, apps[os]));
      const choices = [...new Set(reported.flatMap(a => a.approved_apps || []))]
        .filter(path => !apps[os].includes(path));
      return appGroup(os, apps[os], true) + (choices.length && apps[os].length < 6
        ? `<div class="approved-choices" data-os="${os}"><small>Allowed on a managed computer</small>
          <div class="flex">${choices.map(path =>
            `<button type="button" data-pick="${esc(path)}" title="${esc(path)}">${icon("plus")}${esc(appName(path))}</button>`
          ).join("")}</div></div>` : "");
    }).join("") || "<small>Select a computer to see its apps.</small>";
    for (const input of groups.querySelectorAll("input")) {
      const group = input.closest("[data-os]");
      input.value = searches.get(group.dataset.os) || "";
      filter(group, input);
    }
    lucide.createIcons();
  };
  groups.addEventListener("agent-report", () => {
    if (!$("#app-dialog") && snapshot !== signature()) refresh();
  });
  groups.onclick = (event) => {
    const button = event.target.closest("button");
    if (!button) return;
    const os = button.closest("[data-os]").dataset.os;
    if (button.dataset.pick) {
      const path = button.dataset.pick;
      const index = apps[os].indexOf(path);
      if (index >= 0) apps[os].splice(index, 1);
      else if (apps[os].length < 6) apps[os].push(path);
      const scroll = button.closest(".app-options")?.scrollTop;
      refresh();
      const next = [...groups.querySelectorAll(`[data-os="${os}"] [data-pick]`)].find(b => b.dataset.pick === path);
      if (next && scroll !== undefined) next.closest(".app-options").scrollTop = scroll;
      next?.focus({preventScroll:true});
      return;
    }
    const { edit, remove, add } = button.dataset;
    appDialog(os, apps[os], add === undefined ? Number(edit ?? remove) : undefined, remove !== undefined, refresh);
  };
  $("#targetHelp").textContent = "One computer runs each job. It must allow all required apps for its platform.";
  $("#pool").onchange = access.onchange = refresh;
  refresh();
}

export { flowForm };
