import { btn, icon, link, row, tag } from "./components/markup.js";
import { session, view } from "./core/state.js";
import { empty, joined, list, onOff, titlebar } from "./components/list.js";
import { pages, platforms, roleHelp } from "./core/navigation.js";
import { admin } from "./core/permissions.js";
import { workflowList } from "./features/workflows/list.js";
import { runTable } from "./features/runs/history.js";
import { fmt, nameOf, pendingRuns } from "./core/selectors.js";
import { statusTag } from "./components/status.js";
import { computerRow, computerTable, hostList, modeBadge } from "./features/computers/inventory.js";
import { computerStatus } from "./core/computers.js";
import { skillList } from "./features/skills/list.js";
import { eventPanel } from "./features/audit/events.js";
import { mailboxStatus } from "./features/workflows/mail.js";

function onboarding() {
  return `<div class="setup"><div class="over">Getting started</div>
 ${row("monitor", "1. Register a computer", "Pair the worker on an isolated Mac, Windows or Linux machine.", session.state.agents.length ? link("agents", "View computers", "check") : btn("agent", "Add computer", "plus", "primary"), "blue")}
 ${row("blocks", "2. Choose a task", "Give Computer Use instructions for a desktop task.", session.state.skills.length ? link("skills", "View skills", "check") : btn("skill", "Create skill", "plus", session.state.agents.length ? "primary" : ""), "gold")}
 ${row("workflow", "3. Connect the steps", "Choose a computer pool, then run manually or add a schedule, email rule or webhook.", btn("flow", "New workflow", "plus", session.state.agents.length && session.state.skills.length ? "primary" : ""))}
 </div>`;
}
function listPage() {
  const head = (text, actions) => titlebar(pages[view.page][0], text, actions);
  switch (view.page) {
    case "workflows": {
      const bar = head(
        "Open a workflow to manage its triggers, or edit its skill and computers.",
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
        "Up to 100 results awaiting admin review, oldest first.",
        btn("lookup", "Find by ID", "search"),
      );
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
                    admin() ? "Review" : "Details",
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
        "Each computer runs one skill at a time.",
        admin() ? btn("host", "Add host", "server") + btn("agent", "Add computer", "plus", "primary") : "",
      );
      return (
        bar +
        (admin() ? '<h2 class="group-title">Workers</h2>' : "") +
        (session.state.agents.length
          ? computerTable("Computer", session.state.agents.map((a) =>
              computerRow(a, platforms[a.platform], modeBadge(a.poll_mode), computerStatus(a))))
          : empty(
              "monitor",
              "No computers registered",
              "Create a registration to get a worker token.",
            )) + hostList()
      );
    }
    case "skills": {
      const bar = head(
        "Each skill is saved as SKILL.md. Edits apply to future runs.",
        admin() ? btn("skill", "Create skill", "plus", "primary") : "",
      );
      return (
        bar +
        (session.state.skills.length
          ? skillList()
          : empty(
              "blocks",
              "No skills yet",
              "Choose a search task or write computer use instructions.",
            ))
      );
    }
    case "users":
      return (
        head(
          "Manage workspace access.",
          btn("user", "Add user", "user-plus", "primary"),
        ) +
        list(
          session.state.users
            .map((u) =>
              row(
                "user-round",
                u.username,
                joined([u.role, u.sso ? "SSO" : "Local account"]),
                onOff(u.enabled) +
                  (u.id === session.me.id
                    ? tag("You", "blue")
                    : btn("edit:" + u.id, "Edit")),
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
        head("Account and deployment status.") +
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
              "shield-check",
              "Single sign-on",
              session.state.sso_enabled
                ? "Your organization’s identity provider handles sign-in. Local accounts can still sign in with a password."
                : "Use Microsoft Entra ID or another OpenID Connect provider. See docs/sso.md.",
              onOff(session.state.sso_enabled, "Enabled", "Not configured"),
            ) +
            mailboxStatus() +
            row(
              "cpu",
              "OpenAI",
              `Model · ${session.state.model}`,
              onOff(session.state.openai_configured, "Key configured", "Key missing") +
                (admin() ? btn("openai", "Edit settings", "settings-2") : ""),
            ) +
            row("shield-check", "Permissions", roleHelp),
        )
      );
  }
}

export { listPage };
