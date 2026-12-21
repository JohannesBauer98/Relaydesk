import { powerFor } from "../../core/computers.js";
import { desktopModes, modeBadge } from "./inventory.js";
import { btn, esc, icon, nameInput, note, select, tag, textBlock } from "../../components/markup.js";
import { setting } from "../../components/setting.js";
import { nameOf } from "../../core/selectors.js";
import { dlg } from "../../components/dom.js";
import { platforms } from "../../core/navigation.js";
import { form } from "../../components/modal.js";
import { api } from "../../core/api.js";
import { done } from "../../commands.js";
import { secret } from "../../components/secret.js";
import { pairing } from "./pairing.js";
import { moreActions } from "../../components/menu.js";
import { session } from "../../core/state.js";

function workerSettings(a) {
  const p = powerFor(a);
  const description = a.poll_mode === "managed" ? "Only apps approved in Relaydesk can be used." :
    a.poll_mode === "desktop" ? "The worker selects apps locally." : "Waiting for a worker report.";
  return `<div class="agent-access"><strong>Desktop mode</strong>
    <div class="between">${modeBadge(a.poll_mode)}${btn("mode:" + a.id, a.poll_mode ? "Change mode" : "Set up mode", "chevron-right")}</div>
    <small>${description}</small></div>
    <div class="agent-settings">${a.desktop_apps ? setting("desktopApps:" + a.id, "blocks", "Manage apps",
      a.approved_apps.length + (a.approved_apps.length === 1 ? " approved app" : " approved apps")) : ""}
    ${setting("power:" + a.id, "power", "Power management",
      p ? esc(nameOf("hosts", p.host_id) + " / " + p.target) : "Not configured")}</div>`;
}
function modeGuide(a) {
  const form = dlg.querySelector("form");
  const heading = dlg.querySelector("#modal-title");
  const title = heading.textContent;
  heading.textContent = a.poll_mode ? "Change desktop mode" : "Set up desktop mode";
  form.hidden = true;
  const guide = document.createElement("section");
  const target = a.poll_mode === "managed" ? "desktop" : "managed";
  guide.innerHTML = `<p>${esc(a.name)} · ${esc(platforms[a.platform])}</p>
    ${Object.keys(desktopModes).map(mode => `<label class="mode-choice">
      <input type="radio" name="mode" value="${mode}" ${mode === target ? "checked" : ""}>
      <span>${modeBadge(mode)} ${mode === a.poll_mode ? tag("Current", "green") : ""}
      <small>${mode === "managed" ? "Admins approve apps in Relaydesk. Each workflow uses a subset." :
        "Computer Use can interact with the full desktop."}</small></span></label>`).join("")}
    <div class="mode-steps" aria-live="polite"></div><hr><button type="button">${icon("arrow-left")}Back to settings</button>`;
  function explain() {
    const mode = guide.querySelector(":checked").value;
    const desktop = mode === "desktop";
    guide.querySelector("[aria-live]").innerHTML = mode === a.poll_mode ?
      note("This is the last mode reported by the worker.") :
      `<h3>Set up on the computer</h3><ol>
      <li>Wait for active work to finish, then stop the agent.</li>
      <li>In Relaydesk Agent, select <strong>${desktopModes[mode][0]}</strong> under Desktop mode. Choose Verify and save, then Start agent.
      For a standalone CLI worker, restart with <code>${desktop ? "--desktop" : "--managed-apps"}</code> and the same server URL and token.</li>
      <li>Check the mode here after reconnecting.${desktop ? "" : " Approve apps under Manage apps."}</li></ol>` +
      note(desktop ? "Starting clears managed approvals. OpenAI receives full-screen screenshots. Use a dedicated session." :
        "The worker shares supported app paths with admins. OpenAI receives the selected window and launcher.");
  }
  guide.onchange = explain;
  guide.querySelector("button").onclick = () => {
    guide.remove();
    heading.textContent = title;
    form.hidden = false;
    form.querySelector('[data-action^="mode:"]').focus();
  };
  dlg.append(guide);
  explain();
  lucide.createIcons();
  guide.querySelector(":checked").focus();
}
function agentForm(agent) {
  form(
    agent ? "Edit computer" : "Add computer",
    '<div class="agent-fields">' + nameInput("Computer name", "Mac mini 01") +
      select(
        "platform",
        "Operating system",
        Object.entries(platforms),
        agent?.platform,
      ) + "</div>" +
      note(
        agent
          ? "Changing the operating system interrupts active work. The token stays valid for the selected platform."
          : "After registration, connect this computer with its one-time token. Choose a Computer Use skill when you create a workflow.",
      ) + (agent ? workerSettings(agent) : ""),
    agent ? "Save changes" : "Register computer",
    async (d) => {
      if (agent) {
        await api(`/agents/${agent.id}`, d, "PATCH");
        return done("Computer updated");
      }
      const a = await api("/agents", d);
      secret("Computer registered", "Agent token", a.token, pairing(a));
    },
    agent ? moreActions("Computer", agent,
      btn("rotate:" + agent.id, "Rotate token", "refresh-cw") +
      btn("switch:" + agent.id, agent.enabled ? "Disable" : "Enable", agent.enabled ? "ban" : "check")) : "",
  );
  if (agent) {
    dlg.querySelector("[name=name]").value = agent.name;
    const platform = dlg.querySelector("[name=platform]");
    platform.onchange = () => { dlg.querySelector(".note").hidden = platform.value === agent.platform; };
    platform.onchange();
  }
}
function deleteComputer(agent) {
  const flows = session.state.workflows.filter((f) => f.agent_ids.includes(agent.id));
  const affected = flows.filter((f) => f.agent_ids.length === 1);
  form(
    "Delete computer",
    note(
      `Delete ${agent.name} and revoke its token? Active work may be incomplete. Run history is kept.`,
    ) +
      (flows.length
        ? textBlock(
            "Remove from workflows: " + flows.map((f) => f.name).join(", "),
          )
        : "") +
      (affected.length
        ? note(
            "These workflows will pause until you assign a new computer and resume them. Queued runs will be cancelled: " +
              affected.map((f) => f.name).join(", "),
          )
        : ""),
    "Delete computer",
    async () => {
      await api(`/agents/${agent.id}`, {}, "DELETE");
      done("Computer deleted");
    },
  );
  dlg.querySelector('[type="submit"]').className = "delete-confirm";
}

export { agentForm, deleteComputer, modeGuide };
