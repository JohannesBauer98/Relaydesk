import { record } from "../../core/diagnostics.js";
import { api } from "../../core/api.js";
import { esc, icon, password, primary, username } from "../../components/markup.js";
import { resetEvents } from "../audit/events.js";
import { session, resetView } from "../../core/state.js";
import { listFilters } from "../../components/search.js";
import { bindForm, closeModal } from "../../components/modal.js";
import { $ } from "../../components/dom.js";
import { logo } from "../../components/brand.js";
import { sync } from "../../sync.js";

async function showSSO(container) {
  try {
    const config = await api("/sso/config");
    if (!container.isConnected || !config?.enabled) return;
    container.innerHTML = `<a href="/api/sso/start" class="button">${icon("shield-check")}Continue with ${esc(config.label || "single sign-on")}</a>${config.required ? "" : "<small>or sign in with a local account</small>"}`;
    if (config.required) {
      container.closest("form").querySelectorAll("label, button[type=submit], [data-action=redeemReset]").forEach(el => el.remove());
      container.querySelector("a").focus();
    }
    lucide.createIcons();
  } catch {
    container.textContent =
      "Could not check single sign-on. Try refreshing the page.";
  }
}
function signIn(hint = "") {
  resetEvents();
  resetView();
  listFilters.workflows = 0;
  session.epoch++;
  session.me = null;
  session.state = null;
  session.syncId++;
  session.loading = false;
  closeModal();
  if (new URLSearchParams(location.search).has("sso_error")) {
    record("SSO_FAILED");
    hint =
      "Single sign-on failed. Please try again or ask an administrator to check your access.";
    history.replaceState(null, "", location.pathname + location.hash);
  }
  document.title = "Sign in · Relaydesk";
  $("#app").innerHTML =
    `<main class="welcome"><form class="login">${logo()}<h1>Sign in</h1><p>Manage your self-hosted workspace.</p><div id="sso"></div>${username}${password()}<label>Authenticator or recovery code <small>(if enabled)</small><input type="password" name="code" maxlength="80" autocomplete="one-time-code"></label><p role="alert">${esc(hint)}</p>${primary("Sign in")}<button class="bare" type="button" data-action="redeemReset">Reset password</button><button class="bare" type="button" data-action="diagnostics">Diagnostics</button></form></main>`;
  void showSSO($("#sso"));
  lucide.createIcons();
  $("input").focus();
  bindForm($(".login"), async (data) => {
    session.me = await api("/login", data);
    session.epoch++;
    await sync(true);
  });
}

export { signIn };
