import { poolSummary } from "../../core/computers.js";
import { pages } from "../../core/navigation.js";
import { admin, canRun } from "../../core/permissions.js";
import { btn, esc, icon, link, row, tag, tile } from "../../components/markup.js";
import { empty, joined, onOff, titlebar } from "../../components/list.js";
import { searchableList } from "../../components/search.js";
import { session } from "../../core/state.js";
import { find, fmt } from "../../core/selectors.js";
import { actionCount } from "./editor.js";
import { mailboxFor } from "./mail.js";
import { triggerSummary } from "./triggers.js";
import { launch } from "./launch.js";

function onboarding() {
  const { agents, openai_configured, model } = session.state;
  const enabled = agents.some(a => a.enabled);
  const computer = agents.length
    ? row("monitor", enabled ? "Computer registered" : "Enable a computer",
        enabled ? "Check the agent’s status and local app permissions." : "All registered computers are disabled.",
        link("agents", "View computers", "arrow-right"))
    : row("monitor", "Register a computer", "Use a dedicated Mac, Windows PC or Linux desktop.",
        btn("agent", "Add computer", "plus", "primary"), "blue");
  const key = openai_configured
    ? row("cpu", "OpenAI key configured", "Workspace model · " + model, link("settings", "View settings", "arrow-right"))
    : row("cpu", "Connect OpenAI", "Each workspace needs its own API key and a model that supports computer use.",
        btn("openai", "Configure OpenAI", "settings-2", enabled ? "primary" : ""));
  const workflow = row("workflow", "Create a workflow",
    "Describe a read-only task and choose which computers can run it.",
    btn("flow", "New workflow", "plus", enabled && openai_configured ? "primary" : ""));
  return `<div class="setup"><div class="over">First workflow</div>${computer}${key}${workflow}</div>`;
}

function flowActions(f) {
  return admin()
    ? btn("editFlow:" + f.id, "Edit", "pencil") +
        `<button type="button" class="bare danger" data-action="deleteFlow:${f.id}" aria-label="Delete ${esc(f.name)}" title="Delete workflow">${icon("trash-2")}</button>`
    : "";
}

function triggers(f, mailbox) {
  const badges = [
    f.schedule && tag("Schedule", "blue", "calendar-clock"),
    f.email && tag("Email", "blue", "mail"),
    f.webhook && tag("Webhook", "blue", "webhook"),
  ].filter(Boolean);
  return `<div class="buttons">${badges.join("") || tag("Manual", "", "play")}</div><small>${esc(mailbox)}</small>`;
}

function workflowRow(f) {
  const machines = f.agent_ids.map(k => find("agents", k));
  const search = [f.name];
  const summary = [poolSummary(machines, f)];
  // Non-admin snapshots omit the plan and all trigger definitions.
  let detail = `<span class="timeout">${esc(f.timeout)} seconds</span>`;
  if (admin()) {
    const steps = find("skills", f.skill_id)?.plan?.steps;
    const mailbox = f.email ? mailboxFor(f)?.label || "Mailbox unavailable" : "";
    search.push(...(steps || []).map(s => s.name), mailbox, triggerSummary(f));
    summary.unshift(actionCount(steps, f.approval));
    detail = triggers(f, mailbox);
  }
  return `<div role="row" class="flow-row" data-status="${f.enabled ? 1 : 2}" data-search="${esc(joined(search).toLowerCase())}">
    <div role="rowheader" class="flex">${tile("workflow")}<div><a href="#workflows/${f.id}">${esc(f.name)}</a><small>${joined(summary)}</small></div></div>
    <div role="cell">${detail}</div>
    <div role="cell">${f.last_run ? esc(fmt(f.last_run)) : "Never"}</div>
    <div role="cell">${onOff(f.enabled, "Active", "Paused")}</div>
    ${canRun() ? `<div role="cell" class="buttons">${flowActions(f)}${launch(f)}</div>` : ""}</div>`;
}

export function workflowsPage() {
  const { workflows } = session.state;
  const actions = admin() && workflows.length ? btn("flow", "New workflow", "plus", "primary") : "";
  const bar = titlebar(pages.workflows[0], "", actions);
  if (!workflows.length)
    return bar + (admin() ? onboarding() : empty("workflow", "No workflows yet", "A workspace administrator can create a workflow."));
  return bar + searchableList(
    ["Active", "Paused"],
    workflows.filter(f => f.enabled).length,
    workflows.length,
    ["Workflow", admin() ? "Triggers" : "Timeout", "Last run", "Status", ...(canRun() ? ["Actions"] : [])],
    workflows.map(workflowRow).join(""),
  );
}
