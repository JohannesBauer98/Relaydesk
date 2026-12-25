import { agentDownloads, devicePlatform } from "./downloads.js";
import { agentVersion, powerFor } from "../../core/computers.js";
import { modeBadge } from "./inventory.js";
import { btn, esc, nameInput, note, select, tag, textBlock } from "../../components/markup.js";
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

function agentSettings(a) {
  const p = powerFor(a);
  return `<div class="agent-access"><strong>Desktop mode</strong>
    <small>Agent ${esc(agentVersion(a))} · Server ${esc(session.state.server_version || "unknown")}</small>
    ${a.compatible === false ? note("Stop this agent and install a matching package from Settings → Downloads. Keep this registration.") : ""}
    <div class="between">${modeBadge(a.poll_mode)}${tag("Read only", "", "lock-keyhole")}</div>
    <small>Change access in Relaydesk Agent → App access on this computer.</small></div>
    <div class="agent-settings">${a.poll_mode === "managed" ? setting("desktopApps:" + a.id, "blocks", "App access",
      a.approved_apps.length + (a.approved_apps.length === 1 ? " allowed app" : " allowed apps")) : ""}
    ${setting("power:" + a.id, "power", "Power management",
      p ? esc(nameOf("hosts", p.host_id) + " / " + p.target) : "Not configured")}</div>`;
}
function agentForm(agent) {
  const platform = agent?.platform || devicePlatform();
  const options = Object.entries(platforms);
  if (!platform) options.unshift(["", "Choose OS"]);
  form(
    agent ? "Edit computer" : "Add computer",
    '<div class="agent-fields">' + nameInput("Computer name", "Mac mini 01") +
      select(
        "platform",
        "Operating system",
        options,
        platform,
      ) + "</div>" +
      (agent
        ? note("Changing the operating system interrupts active work. The token stays valid for the selected platform.") + agentSettings(agent)
        : agentDownloads(platform, session.state.agent_packages)),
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

export { agentForm, deleteComputer };
