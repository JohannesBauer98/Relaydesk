import { $, dlg } from "./components/dom.js";
import { action } from "./actions.js";
import { closeModal, toast } from "./components/modal.js";
import { session } from "./core/state.js";
import { resetEvents } from "./features/audit/events.js";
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
window.addEventListener("hashchange", () => {
  if (!session.state) return;
  if (!dlg.querySelector('[aria-busy="true"]') && !dlg.querySelector(".secret"))
    closeModal();
  session.step = 0;
  resetEvents();
  render();
  window.scrollTo(0, 0);
  if (session.page === "runs" && session.id && !find("runs", session.id)) void fetchOutside(session.id, session.syncId);
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && session.me) void sync();
});
setInterval(() => {
  if (session.me && !document.hidden) void sync();
}, 5000);
void sync();
