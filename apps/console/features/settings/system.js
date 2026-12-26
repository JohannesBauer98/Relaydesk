import { workspaceRow } from "./workspace.js";
import { btn, link, row, tag } from "../../components/markup.js";
import { joined, list, onOff, titlebar } from "../../components/list.js";
import { agentVersion, computerStatus, readyCount } from "../../core/computers.js";
import { platforms, roleHelp } from "../../core/navigation.js";
import { admin, orgAdmin, visible } from "../../core/permissions.js";
import { session } from "../../core/state.js";

function guidance(agent, version) {
  if (!agent.enabled) return "Enable this computer before connecting.";
  if (!agent.agent_version) return "Start a current agent to report its version.";
  if (agent.compatible === false)
    return admin() ? "Install the matching download before starting." : "Ask an administrator for a matching download.";
  if (agent.compatible && version && agent.agent_version !== version)
    return "Patch versions differ. Install the matching agent from Downloads.";
  return "";
}

export function systemOverview() {
  const { agents, server_version: version } = session.state;
  const server = row("server", version ? "Server v" + version : "Server version unknown",
    `${readyCount(agents)} of ${agents.length} desktop agents ready · Use the agent build for this server version.`,
    admin() ? btn("agentPackages", "Downloads", "download") : "", "blue");
  const machines = agents.map(a => row("monitor", a.name,
    joined([platforms[a.platform], agentVersion(a), guidance(a, version)].filter(Boolean)),
    computerStatus(a))).join("");
  return '<h2 class="group-title">System overview</h2>' + list(server + machines);
}

export function settingsPage() {
  const { model, openai_configured, sso_enabled } = session.state;
  const openai = row(
    "cpu", "OpenAI", `Workspace model · ${model || "Not set"}`,
    onOff(openai_configured, "Key configured", "Key missing") +
      (admin() ? btn("openai", "Edit settings", "settings-2") : ""),
  );
  const permissions = visible("members")
    ? row("users", "Permissions", "Choose who can run workflows, review results and manage this workspace.",
        link("members", "Manage members", "arrow-right"))
    : row("users", "Permissions", roleHelp);
  const policy = session.state.mfa_policy;
  const mfa = policy ? row(
    "shield-check", "Two-factor authentication",
    policy.enabled
      ? "Each local user can turn 2FA on or off in Account settings."
      : "Local users sign in with a password only. Their 2FA settings are saved.",
    (policy.enabled ? tag("Optional", "green") : tag("Paused", "gold")) +
      (orgAdmin() ? btn("mfaSettings", policy.enabled ? "Pause 2FA" : "Enable 2FA",
        policy.enabled ? "pause" : "shield-check") : ""),
  ) : "";
  const sso = row(
    "key-round", "Single sign-on",
    sso_enabled
      ? "Sign in through your organization’s identity provider."
      : "Offer Microsoft Entra ID or OpenID Connect alongside local accounts.",
    onOff(sso_enabled, "Enabled", "Not configured") +
      (orgAdmin() ? btn("sso", "Configure SSO", "settings-2") : ""),
  );
  return (
    titlebar("Platform settings") +
    '<h2 class="group-title">Workspace</h2>' + list(workspaceRow() + openai + permissions) +
    '<h2 class="group-title">Organization</h2>' + list(mfa + sso) +
    systemOverview()
  );
}
