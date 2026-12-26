import { $, dlg } from "./components/dom.js";
import { action } from "./actions.js";
import { closeModal, toast } from "./components/modal.js";
import { session, view } from "./core/state.js";
import { render } from "./router.js";
import { find } from "./core/selectors.js";
import { fetchOutside, sync } from "./sync.js";

import { api } from "./core/api.js";
import { signIn } from "./features/auth/session.js";

import { record } from "./core/diagnostics.js";
window.addEventListener("error", () => record("SCRIPT_ERROR"));
window.addEventListener("unhandledrejection", () => record("PROMISE_ERROR"));

window.addEventListener("relaydesk:unauthorized", () => {
  signIn(session.me ? "Session expired. Please sign in again." : "");
});
window.addEventListener("relaydesk:refresh", () => void sync(true));

document.addEventListener("click", async (e) => {
  const account = $(".account[open]");
  if (account && !account.contains(e.target)) account.open = false;
  const more = $(".more-actions[open]");
  if (more && !e.target.closest(".more-actions")) more.open = false;
  const menu = $("#audit-export[open]");
  if (menu && !e.target.closest("#audit-export summary")) menu.open = false;
  const b = e.target.closest("[data-action]");
  if (!b || b.disabled) return;
  const [name, key] = b.dataset.action.split(":");
  try {
    await action(name, Number(key));
  } catch (e) {
    toast(e.message);
  }
});
window.addEventListener("beforeunload", e => {
  if (view.editor?.dirty) {
    e.preventDefault();
    e.returnValue = true;
  }
});
window.addEventListener("hashchange", () => {
  if (!session.state) return;
  if (view.editor?.creating && view.editor.saving && view.editor.dirty && location.hash !== view.lastRoute) {
    history.replaceState(null, "", view.lastRoute);
    toast("Wait for the workflow and triggers to finish saving.");
    return;
  }
  if (view.editor?.dirty && location.hash !== view.lastRoute &&
      !window.confirm("Discard unsaved workflow changes?")) {
    history.replaceState(null, "", view.lastRoute);
    return;
  }
  if (!dlg.querySelector('[aria-busy="true"]') && !dlg.querySelector(".secret"))
    closeModal();
  render();
  window.scrollTo(0, 0);
  if (view.page === "runs" && view.id && !find("runs", view.id))
    void fetchOutside(view.id, session.syncId);
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && session.me) void sync();
});
setInterval(() => {
  if (session.me && !document.hidden) void sync();
}, 5000);
void sync();

window.addEventListener("relaydesk:revoked", async () => {
  signIn("Workspace access changed. Checking available workspaces…");
  const epoch = session.epoch;
  try {
    const spaces = await api("/workspaces");
    if (spaces.length) location.replace("/?workspace=" + spaces[0].id + "#workflows");
    else signIn("No active workspace. Contact your organization administrator.");
  } catch (e) {
    if (session.epoch === epoch) signIn(e.message);
  }
});

document.addEventListener("change", e => {
  if (!e.target.matches("[data-preset]")) return;
  const preset = session.state.access.computer_pools.find(p => p.id === Number(e.target.value));
  if (!preset) return;
  const boxes = e.target.closest("#pool").querySelectorAll("[name=agent]");
  for (const box of boxes) box.checked = preset.agent_ids.includes(Number(box.value));
  boxes[0]?.dispatchEvent(new Event("change", { bubbles: true }));
  boxes[0]?.dispatchEvent(new Event("input", { bubbles: true }));
});

// Automatic state polls must never extend an idle session.
let lastActivity = 0;
function userActivity(event) {
  if (!event.isTrusted || document.hidden || !session.state?.idle_minutes) return;
  if (Date.now() - lastActivity < 15000) return;
  lastActivity = Date.now();
  void api("/identity/activity", {}).catch(() => { lastActivity = 0; });
}
for (const name of ["pointerdown", "keydown", "wheel"]) {
  document.addEventListener(name, userActivity, { passive: true });
}
