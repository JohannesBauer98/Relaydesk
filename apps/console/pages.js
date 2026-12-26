import { btn, icon } from "./components/markup.js";
import { titlebar } from "./components/list.js";
import { pages } from "./core/navigation.js";
import { view } from "./core/state.js";
import { eventPanel } from "./features/audit/events.js";
import { computersPage } from "./features/computers/inventory.js";
import { runTable } from "./features/runs/history.js";
import { approvalsPage } from "./features/runs/inbox.js";
import { settingsPage } from "./features/settings/system.js";
import { usersPage } from "./features/users/list.js";
import { workflowsPage } from "./features/workflows/list.js";
import { membersPage } from "./features/workspaces/members.js";

function auditPage() {
  const actions = btn("onlyAI", "OpenAI requests") +
    `<details id="audit-export"><summary class="button">${icon("download")}Export page${icon("chevron-down")}</summary><div></div></details>`;
  return titlebar(pages.audit[0], "Times are shown in your local time zone.", actions) + eventPanel();
}

const views = {
  workflows: workflowsPage,
  runs: runTable,
  approvals: approvalsPage,
  agents: computersPage,
  members: () => membersPage(location.hash.split("/")[1]),
  users: usersPage,
  audit: auditPage,
  settings: settingsPage,
};

export function listPage() {
  return views[view.page]();
}
