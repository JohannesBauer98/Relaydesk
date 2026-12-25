import { poolSummary } from "../../core/computers.js";
import { admin } from "../../core/permissions.js";
import { btn, esc, icon, tag, tile } from "../../components/markup.js";
import { session } from "../../core/state.js";
import { find, fmt } from "../../core/selectors.js";
import { mailboxFor } from "./mail.js";
import { joined, onOff } from "../../components/list.js";
import { triggerSummary } from "./triggers.js";
import { launch } from "./launch.js";
import { searchableList } from "../../components/search.js";

function flowActions(f) {
  return admin()
    ? btn("editFlow:" + f.id, "Edit", "pencil") +
        `<button type="button" class="bare danger" data-action="deleteFlow:${f.id}" aria-label="Delete ${esc(f.name)}" title="Delete workflow">${icon("trash-2")}</button>`
    : "";
}
function workflowList() {
  const rows = session.state.workflows
    .map((f) => {
      const steps = find("skills", f.skill_id)?.plan?.steps;
      const count = steps?.length || 1;
      const mailbox = f.email
        ? mailboxFor(f)?.label || "Mailbox unavailable"
        : "";
      const machines = f.agent_ids.map(k => find("agents", k));
      return `<div role="row" class="flow-row" data-status="${f.enabled ? 1 : 2}" data-search="${esc(joined([f.name, ...(steps || []).map(s => s.name), mailbox, triggerSummary(f)]).toLowerCase())}">
      <div role="rowheader" class="flex">${tile("workflow")}<div><a href="#workflows/${f.id}">${esc(f.name)}</a><small>${count} action${count === 1 ? "" : "s"} · ${poolSummary(machines, f)}</small></div></div>
      <div role="cell"><div class="buttons">${f.schedule ? tag("Schedule", "blue", "calendar-clock") : ""}${f.email ? tag("Email", "blue", "mail") : ""}${f.webhook ? tag("Webhook", "blue", "webhook") : ""}${!f.schedule && !f.email && !f.webhook ? tag("Manual", "", "play") : ""}</div><small>${esc(mailbox)}</small></div>
      <div role="cell">${f.last_run ? esc(fmt(f.last_run)) : "Never"}</div>
      <div role="cell">${onOff(f.enabled, "Active", "Paused")}</div>
      <div role="cell" class="buttons">${flowActions(f)}${launch(f)}</div></div>`;
    })
    .join("");
  return searchableList(
    ["Active", "Paused"],
    session.state.workflows.filter((f) => f.enabled).length,
    session.state.workflows.length,
    ["Workflow", "Triggers", "Last run", "Status", "Actions"],
    rows,
  );
}

export { workflowList };
