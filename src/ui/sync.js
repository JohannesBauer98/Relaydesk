import { session, view } from "./core/state.js";
import { api } from "./core/api.js";
import { $ } from "./components/dom.js";
import { render, applySnapshot, showOffline } from "./router.js";
import { find } from "./core/selectors.js";

async function sync(force = false) {
  if (session.loading && !force) return;
  session.loading = true;
  const token = ++session.syncId;
  try {
    const previous = session.state;
    const since = (!force && previous?.revision) || "";
    const fresh = await api(`/state?include_audit=false&since=${since}`);
    if (token !== session.syncId) return;
    if (since && since === fresh.revision) {
      fresh.runs = previous.runs;
      fresh.skills = previous.skills;
    }
    const user = fresh.me || await api("/me");
    if (token !== session.syncId) return;
    applySnapshot(user, fresh, force);
    if (
      view.page === "runs" &&
      view.id &&
      !find("runs", view.id) &&
      (force ||
        view.outsideRun?.id !== view.id ||
        ["running", "queued", "pending", "awaiting_approval"].includes(view.outsideRun.status))
    )
      await fetchOutside(view.id, token);
  } catch (e) {
    if (token !== session.syncId) return;
    showOffline(e);
  } finally {
    if (token === session.syncId) session.loading = false;
  }
}
async function fetchOutside(key, token) {
  let run;
  try {
    run = await api(`/runs/${key}`);
  } catch (e) {
    if (token === session.syncId && view.page === "runs" && view.id === key)
      $("#outside")?.replaceChildren(e.message);
    return;
  }
  if (token !== session.syncId || view.page !== "runs" || view.id !== key)
    return;
  if (JSON.stringify(run) !== JSON.stringify(view.outsideRun)) {
    view.outsideRun = run;
    render();
  }
}

export { fetchOutside, sync };
