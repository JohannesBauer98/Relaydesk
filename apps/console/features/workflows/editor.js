import { session } from "../../core/state.js";
import { find } from "../../core/selectors.js";
import { form } from "../../components/modal.js";
import { check, esc, icon, nameInput, note } from "../../components/markup.js";
import { appSummary } from "./applications.js";
import { platforms, reviewHelp } from "../../core/navigation.js";
import { $, dlg } from "../../components/dom.js";
import { joined } from "../../components/list.js";
import { online, poolSummary } from "../../core/computers.js";

function flowForm(f, apply) {
  const body =
    '<div class="flow-layout"><div>' +
    nameInput("Workflow name", "Research public documentation") +
    `<fieldset><legend>Computer pool</legend><p id="targetHelp"></p><div id="pool"></div></fieldset>
 <label>Timeout in seconds<input name="timeout" type="number" min="30" max="1800" value="${f.timeout ?? 180}" required></label>` +
    check(
      "require_approval",
      "Request admin approval of the result",
      f.require_approval,
    ) +
    note(reviewHelp + " Existing triggers stay connected.") + `</div>
    <fieldset id="app-policy">
      <legend>${icon("shield-check")} Desktop permissions</legend>
      <div id="app-groups"></div>
    </fieldset></div>`;
  form(
    "Workflow settings",
    body,
    "Apply settings",
    async (d, fields) => {
      const agent_ids = fields.getAll("agent").map(Number);
      if (!agent_ids.length) throw new Error("Select at least one computer.");
      if (selected().length !== agent_ids.length)
        throw new Error("The computer pool changed. Review the selected computers.");
      const settings = {
        name: d.name, agent_ids,
        require_approval: !!d.require_approval,
        timeout: Number(d.timeout),
      };
      apply(settings);
    },
  );
  dlg.querySelector("[name=name]").value = f.name;
  $("#pool").innerHTML = poolOptions(f);
  const selected = () => Array.from(dlg.querySelectorAll("[name=agent]:checked"),
    el => find("agents", Number(el.value))).filter(a => a?.enabled);
  const groups = $("#app-groups");
  const refresh = () => {
    const machines = selected();
    $("#targetHelp").textContent = poolSummary(machines, f);
    for (const field of dlg.querySelectorAll("[name=agent]")) {
      const agent = find("agents", Number(field.value));
      field.closest("label").querySelector("small").textContent = agent ? poolLabel(agent, f) : "Removed";
    }
    const reports = appSummary(f, machines);
    if (reports === groups.lastReport) return;
    groups.lastReport = reports;
    groups.innerHTML = reports;
    lucide.createIcons();
  };
  $("#pool").onchange = refresh;
  groups.addEventListener("agent-report", refresh);
  refresh();
}

const poolLabel = (a, f) => joined([platforms[a.platform], online(a, f)]);

export function poolOptions(f) {
  const presets = session.state.access?.computer_pools || [];
  const picker = presets.length ? `<label>Apply saved pool<select data-preset><option value="">Choose computers</option>${presets.map(p => `<option value="${p.id}">${esc(p.name)}</option>`).join("")}</select></label>` : "";
  return picker + session.state.agents.filter(a => a.enabled).map(a =>
    `<label class="check"><input type="checkbox" name="agent" value="${a.id}" ${f.agent_ids.includes(a.id) ? "checked" : ""}><span>${esc(a.name)}<small>${esc(poolLabel(a, f))}</small></span></label>`
  ).join("");
}

export { flowForm };
