import { session } from "./core/state.js";
import { api } from "./core/api.js";
import { eventView, loadEvents, resetEvents } from "./features/audit/events.js";
import { newRunFilters } from "./core/filters.js";
import { closeModal } from "./components/modal.js";
import { $ } from "./components/dom.js";
import { render } from "./router.js";
import { refreshManualStatus } from "./features/computers/applications.js";
import { find } from "./core/selectors.js";
import { logo } from "./components/brand.js";
import { btn, esc } from "./components/markup.js";

async function sync(force = false) {
  if (session.loading && !force) return;
  session.loading = true;
  const token = ++session.syncId;
  try {
    const user = await api("/me");
    if (token !== session.syncId) return;
    const fresh = await api("/state");
    if (token !== session.syncId) return;
    const userChanged = session.me && JSON.stringify(session.me) !== JSON.stringify(user);
    if (userChanged) {
      resetEvents();
      session.runFilters = newRunFilters();
      session.lastMarkup = "";
      closeModal();
      session.outsideRun = null;
    }
    const changed =
      force || userChanged || JSON.stringify(fresh) !== JSON.stringify(session.state);
    const table = $("#run-table");
    const runsChanged = table && JSON.stringify(session.state.runs) !== JSON.stringify(fresh.runs);
    session.me = user;
    session.state = fresh;
    const previous = eventView;
    if (changed) {
      render();
      refreshManualStatus();
    }
    if (table?.isConnected) table.refresh(force || runsChanged);
    if (
      previous &&
      previous === eventView &&
      (force ||
        (previous.run &&
          (find("runs", previous.run)
            ? previous.rows?.at(-1)?.id !==
              find("runs", previous.run).last_event_id
            : ["running", "queued", "pending"].includes(session.outsideRun?.status))))
    )
      void loadEvents(previous);
    if ($("#offline")) $("#offline").hidden = true;
    if (
      session.page === "runs" &&
      session.id &&
      !find("runs", session.id) &&
      (force ||
        session.outsideRun?.id !== session.id ||
        ["running", "queued", "pending"].includes(session.outsideRun.status))
    )
      await fetchOutside(session.id, token);
  } catch (e) {
    if (token !== session.syncId) return;
    if ($("#offline")) $("#offline").hidden = false;
    else {
      $("#app").innerHTML =
        `<main class="welcome"><section class="login">${logo()}<h1>Connection failed</h1><p>${esc(e.message)}</p><hr>${btn("refresh", "Try again", "refresh-cw", "primary")}</section></main>`;
      lucide.createIcons();
    }
  } finally {
    if (token === session.syncId) session.loading = false;
  }
}
async function fetchOutside(key, token) {
  let run;
  try {
    run = await api(`/runs/${key}`);
  } catch (e) {
    if (token === session.syncId && session.page === "runs" && session.id === key)
      $("#outside")?.replaceChildren(e.message);
    return;
  }
  if (token !== session.syncId || session.page !== "runs" || session.id !== key) return;
  if (JSON.stringify(run) !== JSON.stringify(session.outsideRun)) {
    session.outsideRun = run;
    render();
  }
}

export { fetchOutside, sync };
