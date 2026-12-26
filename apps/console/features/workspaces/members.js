import { session } from "../../core/state.js";
import { fmt, nameOf } from "../../core/selectors.js";
import { btn, row, tag } from "../../components/markup.js";
import { titlebar, list, joined } from "../../components/list.js";

export function switcher() {
  const spaces = session.state.workspaces;
  if (!spaces?.length) return "";
  if (spaces.length === 1 && !session.me.org_admin)
    return tag(spaces[0].name, "blue", "workflow");
  const current = spaces.find((s) => s.id === session.me.workspace_id);
  return btn(
    "spaces",
    current?.name || "Workspaces",
    "chevron-down",
    "space-switch",
  );
}

function lines(items, render, empty) {
  return items.length ? items.map(render).join("") : row("info", empty, "");
}

export function membersPage(section) {
  const { workspace, members, groups, accounts, roles, computer_pools } =
    session.state.access;
  const tabs = {
    members: "Members",
    groups: "Entra groups",
    accounts: "Service accounts",
    roles: "Roles",
    resources: "Resources",
  };
  if (!Object.hasOwn(tabs, section)) section = "members";
  const actions = {
    members: ["grant", "Add member"],
    groups: ["bindGroup", "Map group"],
    accounts: ["account", "New account"],
    roles: ["newRole", "Create role"],
    resources: ["newPool", "Create pool"],
  };
  const nav = Object.entries(tabs)
    .map(
      ([id, label]) =>
        `<a href="#members/${id}" ${id === section ? 'aria-current="page"' : ""}>${label}</a>`,
    )
    .join("");
  let rows;
  if (section === "members") {
    rows = lines(
      members,
      (m) => {
        const direct = m.source === "Direct";
        return row(
          "user-round",
          m.username,
          joined(
            [
              m.role,
              m.source,
              m.expires_at && "Expires " + fmt(m.expires_at),
              direct && "Grant updated " + fmt(m.reviewed_at),
              m.suspended ||
                (m.permissions && ["Read", ...m.permissions].join(", ")),
            ].filter(Boolean),
          ),
          tag(
            m.suspended ? "Suspended" : m.permissions ? "Active" : "Inactive",
            m.permissions ? "green" : "gold",
          ) +
            (m.suspended
              ? btn("restore:" + m.id, "Restore")
              : (direct
                  ? btn("grant:" + m.id, "Edit") +
                    btn("removeGrant:" + m.id, "Remove")
                  : "") + btn("suspend:" + m.id, "Suspend")),
        );
      },
      "No members",
    );
  } else if (section === "groups") {
    rows = lines(
      groups,
      (g, i) =>
        row(
          "users",
          g.label,
          joined([g.external_id, g.members + " verified members"]),
          tag(g.role, "blue") +
            btn("bindGroup:" + (i + 1), "Edit") +
            btn("removeGroup:" + (i + 1), "Remove"),
        ),
      "No mapped Entra groups",
    );
  } else if (section === "accounts") {
    rows = lines(
      accounts,
      (a) =>
        row(
          "server",
          a.name,
          joined([
            a.owner,
            "Start " + nameOf("workflows", a.workflow_id),
            "Expires " + fmt(a.expires_at),
            "Last used " + fmt(a.last_used),
          ]),
          tag(a.enabled ? "Active" : "Revoked", a.enabled ? "green" : "") +
            btn("rotateService:" + a.id, "Rotate") +
            (a.enabled ? btn("revokeService:" + a.id, "Revoke") : ""),
        ),
      "No service accounts",
    );
  } else if (section === "roles") {
    rows = roles
      .map((r) =>
        row(
          "shield-check",
          r.name,
          ["Read metadata", ...r.permissions].join(" · "),
        ),
      )
      .join("");
  } else {
    rows =
      row(
        "settings-2",
        workspace.cost_center || "Cost center",
        "Estimated this month · $" +
          Number(workspace.estimated).toFixed(2) +
          (workspace.monthly_budget
            ? " of $" + workspace.monthly_budget
            : " · No budget"),
        btn("budget", "Edit budget"),
      ) +
      lines(
        computer_pools,
        (p) =>
          row(
            "monitor",
            p.name,
            p.agent_ids.map((id) => nameOf("agents", id)).join(", "),
            btn("deletePool:" + p.id, "Delete"),
          ),
        "No saved pools",
      ) +
      session.state.skills
        .filter((s) => !s.plan && s.kind === "computer")
        .map((s) =>
          row(
            "workflow",
            s.name,
            "Standalone skill",
            btn("copySkill:" + s.id, "Copy to workspace"),
          ),
        )
        .join("");
  }
  return (
    titlebar(
      "Members and roles",
      workspace.name + " · Manage access to this workspace.",
      btn(...actions[section], "plus", "primary"),
    ) +
    `<div class="access-tabs">${nav}</div>` +
    list(rows)
  );
}
