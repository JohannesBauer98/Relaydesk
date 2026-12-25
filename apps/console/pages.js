import { workspaceSettings } from "./features/settings/workspace.js";
import { systemOverview } from "./features/settings/system.js";
import { approvalInbox } from "./features/runs/approval.js";
import { btn, icon, link, row, tag } from "./components/markup.js";
import { session, view } from "./core/state.js";
import { empty, joined, list, onOff, titlebar } from "./components/list.js";
import { pages, platforms, roleHelp } from "./core/navigation.js";
import { membersPage } from "./features/workspaces/access.js";
import { admin, orgAdmin, permitted } from "./core/permissions.js";
import { workflowList } from "./features/workflows/list.js";
import { runTable } from "./features/runs/history.js";
import { fmt, nameOf, pendingRuns } from "./core/selectors.js";
import { statusTag } from "./components/status.js";
import { computerRow, computerTable, hostList, modeBadge } from "./features/computers/inventory.js";
import { agentVersion, computerStatus } from "./core/computers.js";
import { eventPanel } from "./features/audit/events.js";
import { mailboxStatus } from "./features/workflows/mail.js";

function onboarding() {
  return `<div class="setup"><div class="over">Getting started</div>
 ${row("monitor", "1. Register a computer", "Pair the agent on an isolated Mac, Windows or Linux machine.", session.state.agents.length ? link("agents", "View computers", "check") : btn("agent", "Add computer", "plus", "primary"), "blue")}
 ${row("workflow", "2. Create a workflow", "Choose a computer pool, then run manually or add a schedule, email rule or webhook.", btn("flow", "New workflow", "plus", session.state.agents.length ? "primary" : ""))}
 </div>`;
}
function listPage() {
  const head = (text, actions) => titlebar(pages[view.page][0], text, actions);
  switch (view.page) {
    case "workflows": {
      const bar = head(
        "Open a workflow to edit steps, triggers and computer access.",
        admin() && session.state.workflows.length
          ? btn("flow", "New workflow", "plus", "primary")
          : "",
      );
      if (!session.state.workflows.length)
        return (
          bar +
          (admin()
            ? onboarding()
            : empty(
                "workflow",
                "No workflows yet",
                "An administrator can create your first workflow.",
              ))
        );
      return bar + workflowList();
    }
    case "runs":
      return runTable();
    case "approvals": {
      const runs = pendingRuns();
      const bar = head(
        "Action requests and completed results awaiting review.",
        btn("lookup", "Find by ID", "search"),
      ) + approvalInbox();
      if (!runs.length)
        return (
          bar +
          empty(
            "inbox",
            "No pending results",
            "Results that need review will appear here.",
          )
        );
      return (
        bar +
        list(
          runs
            .map((r) =>
              row(
                "history",
                `#${r.id} · ${nameOf("workflows", r.workflow_id)}`,
                joined(
                  [
                    r.source,
                    r.actor,
                    r.agent_id ? nameOf("agents", r.agent_id) : "Unassigned",
                    r.last_event,
                    fmt(r.created_at),
                  ].filter(Boolean),
                ),
                statusTag(r.status) +
                  link(
                    "runs/" + r.id,
                    permitted("review") ? "Review" : "Details",
                  ),
                "blue",
              ),
            )
            .join(""),
        )
      );
    }
    case "agents": {
      const bar = head(
        "Each computer runs one job at a time." + (session.state.server_version ? " Server v" + session.state.server_version : ""),
        admin() ? btn("host", "Add host", "server") + btn("agent", "Add computer", "plus", "primary") : "",
      );
      return (
        bar +
        (admin() ? '<h2 class="group-title">Desktop agents</h2>' : "") +
        (session.state.agents.length
          ? computerTable("Computer", session.state.agents.map((a) =>
              computerRow(a, platforms[a.platform] + " · " + agentVersion(a), modeBadge(a.poll_mode), computerStatus(a))))
          : empty(
              "monitor",
              "No computers registered",
              "Create a registration to get an agent token.",
            )) + hostList()
      );
    }
    case "members": return membersPage(location.hash.split("/")[1]);
    case "users":
      return (
        head(
          "Manage organization accounts and access to the initial workspace. Use Members for workspace roles.",
          btn("reviews", "Access reviews", "shield-check") +
          btn("allSessions", "Sessions", "monitor") +
          btn("user", "Add user", "user-plus", "primary"),
        ) +
        list(
          session.state.users
            .map((u) =>
              row(
                "user-round",
                u.username,
                joined([u.role, u.sso ? "SSO" : "Local account", u.mfa && "MFA enabled",
                  u.emergency && "Emergency admin", u.directory_blocked && "Directory suspended"].filter(Boolean)),
                onOff(u.enabled) +
                  (u.id === session.me.id
                    ? tag("You", "blue")
                    : (u.enabled && !u.sso ? btn("resetUser:" + u.id, "Reset password") : "") +
                      btn("edit:" + u.id, "Edit")),
              ),
            )
            .join(""),
        )
      );
    case "audit":
      return (
        head(
          "Times are shown in your local time zone.",
          btn("onlyAI", "OpenAI requests") +
            `<details id="audit-export"><summary class="button">${icon("download")}Export page${icon("chevron-down")}</summary><div></div></details>`,
        ) + eventPanel()
      );
    case "settings":
      return (
        head("Workspace, account and deployment settings.") + workspaceSettings() + systemOverview() +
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
}

export { listPage };
