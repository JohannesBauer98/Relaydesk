import { btn, row, tag } from "../../components/markup.js";
import { joined, list, onOff, titlebar } from "../../components/list.js";
import { pages } from "../../core/navigation.js";
import { session } from "../../core/state.js";

function userRow(user) {
  const details = [
    user.role,
    user.sso ? "SSO" : "Local account",
    user.mfa && (session.state.mfa_policy?.enabled === false ? "MFA paused" : "MFA enabled"),
    user.emergency && "Emergency admin",
    user.directory_blocked && "Directory suspended",
  ];
  const reset = user.enabled && !user.sso ? btn("resetUser:" + user.id, "Reset password") : "";
  const actions = user.id === session.me.id ? tag("You", "blue") : reset + btn("edit:" + user.id, "Edit");
  return row("user-round", user.username, joined(details.filter(Boolean)), onOff(user.enabled) + actions);
}

export function usersPage() {
  const bar = titlebar(
    pages.users[0],
    "Manage organization accounts here. Assign workspace roles under Members.",
    btn("reviews", "Access reviews", "shield-check") +
      btn("allSessions", "Sessions", "monitor") +
      btn("user", "Add user", "user-plus", "primary"),
  );
  return bar + list(session.state.users.map(userRow).join(""));
}
