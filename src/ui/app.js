import { $, dlg } from "./components/dom.js";
import { action } from "./actions.js";
import { closeModal, toast } from "./components/modal.js";
import { session, view } from "./core/state.js";
import { render } from "./router.js";
import { find } from "./core/selectors.js";
import { fetchOutside, sync } from "./sync.js";

import { signIn } from "./features/auth/session.js";

window.addEventListener("relaydesk:unauthorized", () => {
  signIn(session.me ? "Session expired. Please sign in again." : "");
});
window.addEventListener("relaydesk:refresh", () => void sync(true));

document.addEventListener("click", async (e) => {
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
