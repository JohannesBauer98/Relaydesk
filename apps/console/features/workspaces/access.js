import { session } from "../../core/state.js";
import { api } from "../../core/api.js";
import {
  btn,
  esc,
  row,
  tag,
  nameInput,
  select,
  note,
} from "../../components/markup.js";
import { nameOf } from "../../core/selectors.js";
import { modal, form } from "../../components/modal.js";
import { secret } from "../../components/secret.js";
import { done } from "../../commands.js";

const access = () => session.state.access;
const revision = () => access().workspace.revision;
const options = (rows) => rows.map((item) => [item.id, item.name]);
const roleField = (role) =>
  select(
    "role",
    "Workspace role",
    access().roles.map((r) => [r.name, r.name]),
    role || "viewer",
  );
const member = (id) => access().members.find((m) => m.id === id);
const expiry =
  '<label>Expires after (days, optional)<input type="number" min="1" max="365" name="days"></label>';

function navigate(id) {
  location.assign("/?workspace=" + id + "#workflows");
}

async function save(path, data, method, message = "Access updated") {
  const result = await api(path, data, method);
  if (result?.token)
    return secret("Service account", "Bearer token", result.token, "");
  done(message);
}

function remove(title, description, path) {
  form(title, note(description), title, () => save(path, {}, "DELETE"));
}

export const workspaceActions = {
  spaces() {
    modal(
      "Workspaces",
      session.state.workspaces
        .map((s) =>
          row(
            "workflow",
            s.name,
            ["Read", ...s.permissions].join(", "),
            s.id === session.me.workspace_id
              ? tag("Current", "green")
              : btn("switchSpace:" + s.id, "Switch"),
          ),
        )
        .join(""),
      session.me.org_admin
        ? btn("newSpace", "New workspace", "plus", "primary")
        : "",
    );
  },
  switchSpace: navigate,
  newSpace() {
    form(
      "New workspace",
      nameInput("Workspace name") +
        note(
          "You will become its first workspace admin. This assignment is audited.",
        ),
      "Create workspace",
      async (d) => navigate((await api("/workspaces", d)).id),
    );
  },
  grant(id) {
    const m = access().members.find(
      (x) => x.id === id && x.source === "Direct",
    );
    const version = revision();
    form(
      m ? "Review membership" : "Add member",
      (m
        ? note(m.username)
        : '<label>Existing username<input name="username" required></label>') +
        roleField(m?.role) +
        expiry +
        note(
          "Organization admins confirm access under Users. Leave days blank for permanent access. Group grants remain in effect.",
        ),
      m ? "Confirm access" : "Add member",
      (d) =>
        save(
          "/members/" + encodeURIComponent(m?.username || d.username),
          { role: d.role, days: Number(d.days) || null, revision: version },
          "PUT",
        ),
    );
  },
  removeGrant(id) {
    remove(
      "Remove direct role",
      member(id).username + " may still have access through a group.",
      "/members/" + id + "?version=" + revision(),
    );
  },
  suspend(id) {
    const m = member(id),
      version = revision();
    form(
      "Suspend workspace access",
      note(
        "Block all direct and group access for " +
          m.username +
          " in " +
          access().workspace.name +
          ". Other workspaces stay active.",
      ) +
        row(
          "history",
          m.queued + (m.queued === 1 ? " queued run" : " queued runs"),
          "Cancel before dispatch",
        ) +
        row(
          "monitor",
          m.running + (m.running === 1 ? " running job" : " running jobs"),
          "Interrupt and check computers for partial effects.",
        ) +
        nameInput("Reason"),
      "Suspend access",
      (d) =>
        save("/members/" + id + "/suspend", {
          reason: d.name,
          revision: version,
        }),
    );
  },
  restore(id) {
    remove(
      "Restore access",
      member(id).username + " will regain all current grants.",
      "/members/" + id + "/suspension?version=" + revision(),
    );
  },
  bindGroup(index) {
    const g = access().groups[index - 1],
      version = revision();
    form(
      "Map Entra group",
      (g
        ? note(g.label + " · " + g.members + " verified members affected")
        : nameInput("Group label") +
          '<label>Group object ID<input name="gid" required></label>') +
        roleField(g?.role),
      "Save mapping",
      (d) =>
        save(
          "/group-bindings/" + encodeURIComponent(g?.external_id || d.gid),
          { role: d.role, name: g?.label || d.name, revision: version },
          "PUT",
        ),
    );
  },
  removeGroup(index) {
    const g = access().groups[index - 1];
    remove(
      "Remove mapping",
      g.label + " · " + g.members + " verified members affected",
      "/group-bindings/" + g.external_id + "?version=" + revision(),
    );
  },
  newRole() {
    form(
      "Create role",
      nameInput() +
        note(
          "All roles can read metadata. Run and review include content access.",
        ) +
        ["run", "content", "review", "audit"]
          .map(
            (key) =>
              `<label class="check"><input type="checkbox" name="permission" value="${key}">${key}</label>`,
          )
          .join(""),
      "Create role",
      (d, fields) =>
        save("/roles", {
          name: d.name,
          permissions: fields.getAll("permission"),
        }),
    );
  },
  newPool() {
    form(
      "Create computer pool",
      nameInput() +
        note(
          "Apply this selection in Workflow settings. Saved workflows retain their own selection.",
        ) +
        session.state.agents
          .filter((a) => a.enabled)
          .map(
            (a) =>
              `<label class="check"><input type="checkbox" name="agent" value="${a.id}">${esc(a.name)}</label>`,
          )
          .join(""),
      "Create pool",
      (d, fields) =>
        save("/pools", {
          name: d.name,
          agent_ids: fields.getAll("agent").map(Number),
        }),
    );
  },
  deletePool(id) {
    remove(
      "Delete pool",
      "Existing workflow selections will stay in place.",
      "/pools/" + id,
    );
  },
  account() {
    form(
      "New service account",
      nameInput() +
        select(
          "workflow",
          "Allowed workflow",
          options(session.state.workflows),
        ) +
        note(
          "You will own this account. Its token can only start the selected workflow and expires in 90 days.",
        ),
      "Create account",
      (d) =>
        save("/service-accounts", {
          name: d.name,
          workflow_id: Number(d.workflow),
        }),
    );
  },
  rotateService(id) {
    form(
      "Rotate token",
      note(
        "You will take ownership. The previous token stops working immediately.",
      ),
      "Rotate token",
      () => save("/service-accounts/" + id + "/rotate", {}),
    );
  },
  revokeService(id) {
    remove(
      "Revoke token",
      "New requests with this token will fail.",
      "/service-accounts/" + id,
    );
  },
  budget() {
    const w = access().workspace;
    form(
      "Monthly budget",
      `<label>Cost center<input name="center" maxlength="64" value="${esc(w.cost_center)}"></label><label>Budget in USD<input type="number" min="1" name="budget" value="${esc(w.monthly_budget)}"></label>` +
        note(
          "Estimates cover reported token costs this month (UTC). If your server reserves funds per model decision, a missing or exhausted budget stops runs.",
        ),
      "Save",
      (d) =>
        save(
          "/budget",
          { cost_center: d.center, monthly_budget: Number(d.budget) || null },
          "PUT",
        ),
    );
  },
  copySkill(id) {
    form(
      "Copy standalone skill",
      nameInput("New name") +
        select(
          "target",
          "Destination",
          options(
            session.state.workspaces.filter(
              (s) =>
                s.id !== session.me.workspace_id &&
                s.permissions.includes("admin"),
            ),
          ),
        ) +
        note(
          "Review the instructions for sensitive information before sharing. Future edits stay separate.",
        ),
      "Copy skill",
      (d) =>
        save("/skills/" + id + "/copy/" + Number(d.target), { name: d.name }),
    );
  },
  resourceAccess(id) {
    const s = session.state,
      f = s.workflows.find((w) => w.id === id);
    modal(
      "Resource access",
      note(access().workspace.name + " · " + f.name) +
        row(
          "monitor",
          "Computer pool",
          f.agent_ids.map((k) => nameOf("agents", k)).join(", "),
        ) +
        row("workflow", "Skill", nameOf("skills", f.skill_id)) +
        row(
          "server",
          "Service accounts",
          access()
            .accounts.filter((a) => a.workflow_id === id && a.enabled)
            .map((a) => a.name)
            .join(", ") || "None",
        ) +
        row(
          "users",
          "Inputs and results",
          "Only roles with content access can read run data.",
        ),
    );
  },
};
