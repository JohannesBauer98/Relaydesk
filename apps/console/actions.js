import { securityActions } from "./features/users/security.js";
import { startRename, cancelRename } from "./features/settings/workspace.js";
import { closeModal } from "./components/modal.js";
import { sync } from "./sync.js";
import { api } from "./core/api.js";
import { signIn } from "./features/auth/session.js";
import { copySecret } from "./components/secret.js";
import { passwordForm, userForm } from "./features/users/forms.js";
import { find } from "./core/selectors.js";
import { workspaceActions } from "./features/workspaces/access.js";
import { admin, orgAdmin } from "./core/permissions.js";
import { ssoForm } from "./features/settings/sso.js";
import { mailboxForm } from "./features/settings/mail.js";
import { openaiForm } from "./features/settings/openai.js";
import { listFilters } from "./components/search.js";
import { view } from "./core/state.js";
import { render } from "./router.js";
import { auditActions } from "./features/audit/actions.js";
import { computersActions } from "./features/computers/actions.js";
import { workflowsActions } from "./features/workflows/actions.js";
import { runsActions } from "./features/runs/actions.js";

import { diagnostics } from "./features/diagnostics.js";

const actions = {
  ...securityActions,
  diagnostics,
  ...workspaceActions,
  renameWorkspace: () => startRename(render),
  cancelRename: () => cancelRename(render),
  ...auditActions,
  ...computersActions,
  ...workflowsActions,
  ...runsActions,
  close() {
    return closeModal();
  },
  refresh() {
    return sync(true);
  },
  logout() {
    return api("/logout", {}).then(() => {
      location.hash = "";
      signIn();
    });
  },
  copy() {
    return copySecret();
  },
  user() {
    return userForm();
  },
  edit(k) {
    return userForm(find("users", k));
  },
  sso() {
    if (orgAdmin()) return ssoForm();
  },
  mailbox: mailboxForm,
  openai() {
    if (admin()) return openaiForm();
    return;
  },
  password() {
    return passwordForm();
  },
  filter(k) {
    listFilters[view.page] = k;
    return render();
  },
};

export function action(name, key) {
  if (Object.hasOwn(actions, name)) return actions[name](key);
}
