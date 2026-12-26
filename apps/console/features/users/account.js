import { btn, esc, icon, tag } from "../../components/markup.js";
import { session } from "../../core/state.js";

export function accountMenu() {
  const { username, role, sso } = session.me;
  const { mfa_policy, mfa_enrolled } = session.state;
  const factorStatus = mfa_policy?.enabled === false
    ? "Paused by organization"
    : mfa_enrolled ? "On" : "Off";
  const security = sso
    ? "<p>Your identity provider manages your password and two-factor authentication.</p>"
    : btn("password", "Change password", "key-round", "bare") +
      `<button type="button" class="bare" data-action="mfa">${icon("shield-check")}
        <span>Two-factor authentication${mfa_policy ? `<small>${factorStatus}</small>` : ""}</span>
      </button>`;
  return `<details class="account">
    <summary aria-label="Account settings for ${esc(username)}, workspace ${esc(role)}" title="${esc(username)}">
      <span class="avatar" aria-hidden="true">${esc(username.slice(0, 2).toUpperCase())}</span>
      <span class="account-name">
        <strong>${esc(username)}</strong>
        <small><span>Workspace </span>${esc(role)}</small>
      </span>
      ${icon("chevron-up")}
    </summary>
    <div class="account-menu">
      <div class="between"><strong>Account settings</strong>${tag(sso ? "SSO" : "Local")}</div>
      ${security}
      ${btn("sessions", "Active sessions", "monitor", "bare")}
      <hr>
      ${btn("logout", "Sign out", "log-out", "bare danger")}
    </div>
  </details>`;
}

export function bindAccountMenu(open) {
  const account = document.querySelector(".account");
  const trigger = account.querySelector("summary");
  account.open = open;
  function close() {
    account.open = false;
    trigger.focus({ preventScroll: true });
  }
  account.onkeydown = event => {
    if (account.open && event.key === "Escape") close();
  };
  account.addEventListener("focusout", event => {
    if (event.relatedTarget && !account.contains(event.relatedTarget)) account.open = false;
  });
  // Return focus to the visible trigger before an action opens a dialog.
  account.onclick = event => {
    if (event.target.closest("[data-action]")) close();
  };
}
