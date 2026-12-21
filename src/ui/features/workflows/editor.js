import { session } from "../../core/state.js";
import { find, retired } from "../../core/selectors.js";
import { form, modal } from "../../components/modal.js";
import { btn, check, esc, icon, nameInput, note, select } from "../../components/markup.js";
import { appSummary } from "./applications.js";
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
      <legend>${icon("shield-check")} Desktop permissions</legend>
      <div id="app-groups"></div>
    </fieldset></div>`;
  form(
    f ? "Edit workflow" : "New workflow",
    body,
    f ? "Save changes" : "Create workflow",
    async (d, fields) => {
      const agent_ids = fields.getAll("agent").map(Number);
      if (!agent_ids.length) throw new Error("Select at least one computer.");
      if (selected().length !== agent_ids.length)
        throw new Error("The computer pool changed. Review the selected computers.");
      const w = await api(
        f ? "/workflows/" + f.id : "/workflows",
        {
          name: d.name,
          skill_id: Number(d.skill_id),
          agent_ids,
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
    `<label class="check"><input type="checkbox" name="agent" value="${a.id}" ${(f ? f.agent_ids.includes(a.id) : agents.length === 1) ? "checked" : ""}><span>${esc(a.name)}<small>${esc(joined([platforms[a.platform], online(a)]))}</small></span></label>`
  ).join("");
  const selected = () => Array.from(dlg.querySelectorAll("[name=agent]:checked"),
    el => find("agents", Number(el.value))).filter(a => a?.enabled);
  const groups = $("#app-groups");
  const refresh = () => {
    const reports = appSummary(f, selected());
    if (reports === groups.lastReport) return;
    groups.lastReport = reports;
    groups.innerHTML = reports;
    lucide.createIcons();
  };
  $("#targetHelp").textContent = "One computer runs each job using its local access settings.";
  $("#pool").onchange = refresh;
  groups.addEventListener("agent-report", refresh);
  refresh();
}

export { flowForm };
