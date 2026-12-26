import { workspaceSettings } from "./workspace.js";
import { mailboxStatus } from "../workflows/mail.js";
import { btn, row, tag } from "../../components/markup.js";
import { joined, list, onOff, titlebar } from "../../components/list.js";
import { agentVersion, computerStatus, readyCount } from "../../core/computers.js";
import { pages, platforms, roleHelp } from "../../core/navigation.js";
import { admin, orgAdmin } from "../../core/permissions.js";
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
  return '<h2 class="group-title">System overview</h2>' + list(server + machines) +
    '<h2 class="group-title">Account and services</h2>';
}

export function settingsPage() {
  return (
    titlebar(pages.settings[0]) + workspaceSettings() + systemOverview() +
    list(
      row(
        "user-round",
        session.me.username,
        joined([session.me.role, session.me.sso ? "SSO account" : "Local account"]),
        session.me.sso
          ? tag("Managed by provider", "blue")
          : btn("password", "Change password", "key-round"),
      ) +
        row(
          "monitor", "Active sessions", "View sign-ins and revoke access on other devices.",
          btn("sessions", "View sessions", "monitor"),
        ) +
        (session.me.sso ? "" : row("shield-check", "Two-factor authentication",
          "Protect local sign-in with an authenticator app and recovery codes.",
          btn("mfa", "Manage MFA", "shield-check"))) +
        row(
          "shield-check",
          "Single sign-on",
          session.state.sso_enabled
            ? "Sign in through your organization’s identity provider."
            : "Offer Microsoft Entra ID or OpenID Connect alongside local accounts.",
          onOff(session.state.sso_enabled, "Enabled", "Not configured") +
            (orgAdmin() ? btn("sso", "Configure SSO", "settings-2") : ""),
        ) +
        mailboxStatus() +
        row(
          "cpu",
          "OpenAI",
          `Workspace model · ${session.state.model || "Not set"}`,
          onOff(session.state.openai_configured, "Key configured", "Key missing") +
            (admin() ? btn("openai", "Edit settings", "settings-2") : ""),
        ) +
        row("shield-check", "Permissions", roleHelp),
    )
  );
}
