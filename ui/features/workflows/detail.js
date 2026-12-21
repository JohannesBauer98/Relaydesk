import { find, retired } from "../../core/selectors.js";
import { triggerPanel, triggerSummary } from "./triggers.js";
import { btn, esc, icon, link, note, row, textBlock, tile } from "../../components/markup.js";
import { platforms, reviewHelp } from "../../core/navigation.js";
import { computerStatus } from "../../core/computers.js";
import { appSummary } from "./applications.js";
import { session } from "../../core/state.js";
import { details, joined, titlebar } from "../../components/list.js";
import { flowActions } from "./list.js";
import { admin } from "../../core/permissions.js";
import { launch } from "./launch.js";

function workflow(f) {
  const skill = find("skills", f.skill_id);
  const machines = f.agent_ids.map((k) => find("agents", k)).filter(Boolean);
  const isActive = machines.some((a) => a.enabled && a.online);
  const panels = [
    ["Triggers", "zap", triggerSummary(f), "blue", triggerPanel(f)],
    [
      "Computer pool",
      "monitor",
      `${machines.length} registered · ${f.app_paths ? "Restricted apps" : machines.filter((a) => a.enabled && a.online).length + " online"}`,
      "",
      `<p>One available worker claims each job.</p>${machines.map((a) => row("monitor", a.name, platforms[a.platform], computerStatus(a))).join("")}${link("agents", "Manage computers", "arrow-right")}${skill && !retired(skill) ? appSummary(f) : ""}`,
    ],
    [
      "Skill",
      "blocks",
      skill?.name,
      "gold",
      `<h3>${skill && retired(skill) ? "Retired skill" : "Computer Use"}</h3>${textBlock(skill?.instructions)}${skill && !retired(skill) ? note("Model · " + session.state.model) : ""}`,
    ],
    [
      "Completion",
      "shield-check",
      f.require_approval ? "Request approval" : "Finish automatically",
      "green",
      details([
        ["Timeout", `${f.timeout} seconds`],
        ["Review", f.require_approval ? "Admin approval" : "None"],
      ]) + (f.require_approval ? note(reviewHelp) : ""),
    ],
  ];
  const warn = !machines.length
    ? "No computers remain. Edit the workflow to assign a computer before resuming."
    : !f.enabled
      ? "This workflow is paused."
      : !isActive
        ? "No computers in this pool are online. Jobs may wait in the queue."
        : skill && !retired(skill) && !session.state.openai_configured
          ? "The server needs an OpenAI API key."
          : "";
  return (
    titlebar(
      f.name,
      joined([
        `Workflow #${session.id}`,
        f.enabled ? "Active" : "Paused",
        `${f.timeout}s timeout`,
      ]),
      flowActions(f) +
        (admin() && machines.length
          ? btn(
              "toggle:" + session.id,
              f.enabled ? "Pause" : "Resume",
              f.enabled ? "pause" : "play",
            )
          : "") +
        launch(f),
    ) +
    (warn ? `<div class="warning">${esc(warn)}</div>` : "") +
    `<div class="editor"><div class="canvas"><div class="over">Workflow</div>${panels.map(([title, i, value, c], k) => `<button data-action="panel:${k}" class="node ${k === session.step ? "selected" : ""}" aria-pressed="${k === session.step}">${tile(i, c)}<span>${title}<span class="sub">${esc(value)}</span></span>${icon("chevron-right")}</button>`).join('<div class="connector"></div>')}</div>
 <section class="panel"><div class="between"><h2>${panels[session.step][0]}</h2><small>Step ${session.step + 1} of 4</small></div><hr>${panels[session.step][4]}</section></div>`
  );
}

export { workflow };
