import { bindRename } from "./features/settings/workspace.js";
import { bindApprovalReview } from "./features/runs/approval.js";
import { refreshRunPool } from "./features/workflows/launch.js";
import { refreshAppAccess } from "./features/computers/applications.js";
import { closeModal } from "./components/modal.js";
import { find, pendingRuns } from "./core/selectors.js";
import { pages } from "./core/navigation.js";
import { switcher } from "./features/workspaces/members.js";
import { accountMenu, bindAccountMenu } from "./features/users/account.js";
import { admin, visible } from "./core/permissions.js";
import { session, view, resetView } from "./core/state.js";
import { btn, esc, icon, link, note, tag } from "./components/markup.js";
import { logo } from "./components/brand.js";
import { bindWorkflow } from "./features/workflows/steps.js";
import { workflow } from "./features/workflows/detail.js";
import { runDetail } from "./features/runs/detail.js";
import { listPage } from "./pages.js";
import { $, dlg } from "./components/dom.js";
import { bindRunTable } from "./features/runs/history.js";
import {
  bindEvents,
  resetEvents,
  eventView,
  loadEvents,
} from "./features/audit/events.js";
import { filterList, listFilters } from "./components/search.js";

function shell(content, creating) {
  const pending = pendingRuns().length + (session.state.action_requests?.length || 0);
  const nav = Object.entries(pages)
    .filter(([k]) => visible(k))
    .map(
      ([k, [text, i]]) =>
        (k === "workflows" || k === "agents"
          ? `<div class="over">${k === "agents" ? "Management" : "Automation"}</div>`
          : "") +
        `<a href="#${k}" ${view.page === k ? 'aria-current="page" class="active"' : ""}>${icon(i)}${text}${k === "approvals" && pending ? `<span class="push">${pending}</span>` : ""}</a>`,
    )
    .join("");
  return `<div class="workspace"><aside>${logo()}${switcher()}<nav>${nav}</nav>${accountMenu()}</aside>
 <main><header><div class="flex">${link(view.page, pages[view.page][0], pages[view.page][1], "bare")}${view.id ? icon("chevron-right") + `#${view.id}` : creating ? icon("chevron-right") + "New workflow" : ""}</div><div class="flex">${tag("Self-hosted", "", "server")}${btn("refresh", "Refresh", "refresh-cw", "bare")}</div></header>
 <div id="offline" role="alert" hidden>Connection lost. Displaying the last update. Retrying…</div>
 ${content}</main></div>`;
}
function render() {
  if (!session.state) return;
  if (location.hash !== view.lastRoute) {
    view.editor = null;
    view.rename = null;
    view.step = 1;
    resetEvents();
  }
  const [key, raw] = location.hash.slice(1).split("/");
  view.page =
    Object.hasOwn(pages, key) && visible(key)
      ? key
      : "workflows";
  view.id =
    ["runs", "workflows"].includes(view.page) && /^\d+$/.test(raw)
      ? Number(raw)
      : 0;
  document.title = `${pages[view.page][0]} · Relaydesk`;
  const creating = key === "workflows" && raw === "new" && admin();
  const entering = location.hash !== view.lastRoute;
  let html;
  if (creating) html = workflow();
  else if (view.page === "workflows" && view.id) {
    const f = find("workflows", view.id);
    html = f ? workflow(f) : note("Workflow not found.");
  } else if (view.page === "runs" && view.id) {
    const r =
      find("runs", view.id) ||
      (view.outsideRun?.id === view.id ? view.outsideRun : null);
    html = r
      ? runDetail(r)
      : `<div id="outside" class="note">Loading run…</div>`;
  } else html = listPage();
  const { scrollLeft = 0, scrollTop = 0 } = $("nav") || {};
  const focus = document.activeElement;
  const target = focus?.dataset?.action || focus?.getAttribute("href");
  // Agent heartbeats update last_seen frequently. Preserve text selection and
  // keyboard focus when a poll has not changed the visible view.
  const next = shell(html, creating);
  // Two audit URLs can render identical shells but need distinct filter bindings.
  if (
    location.hash === view.lastRoute &&
    next === view.lastMarkup &&
    $(".workspace")
  )
    return;
  const accountOpen = !entering && !!view.lastMarkup && !!$(".account[open]");
  view.lastRoute = location.hash;
  view.lastMarkup = next;
  const search = $(`#flow-search[data-page="${view.page}"]`);
  $("#app").innerHTML = next;
  bindAccountMenu(accountOpen);
  bindApprovalReview();
  bindWorkflow(render);
  bindRename(render);
  if (creating && entering) $("#workflow-name").focus();
  else if (focus?.closest(".editor, .creation, #workspace-rename") && focus.id && !dlg.open) {
    const field = document.getElementById(focus.id);
    field?.focus({ preventScroll: true });
    if (field && focus.selectionStart != null)
      field.setSelectionRange(focus.selectionStart, focus.selectionEnd);
  }
  bindEvents();
  const table = $("#run-table");
  if (table) bindRunTable(table);
  if ($("#flow-search")) {
    $("#flow-search").value = search?.value || "";
    $("#flow-search").oninput = filterList;
    if (search && focus === search) $("#flow-search").focus();
    filterList();
  }
  lucide.createIcons();
  $("nav").scrollTo(scrollLeft, scrollTop);
  if (!dlg.open && !entering && focus?.matches(".account summary")) {
    $(".account summary").focus({ preventScroll: true });
  } else if (!dlg.open && target && !(creating && entering)) {
    [...document.querySelectorAll("#app button,#app a")]
      .find((el) => (el.dataset.action || el.getAttribute("href")) === target)
      ?.focus({ preventScroll: true });
  }
}

export { render };

function snapshotKey(state) {
  // The revision covers both arrays, including the latest event for each run.
  return JSON.stringify(state?.revision
    ? { ...state, skills: undefined, runs: undefined }
    : state);
}

export function applySnapshot(user, fresh, force) {
  const userChanged =
    session.me && JSON.stringify(session.me) !== JSON.stringify(user);
  if (userChanged) {
    session.epoch++;
    resetEvents();
    resetView();
    closeModal();
    listFilters.workflows = 0;
  }
  const changed =
    force ||
    userChanged ||
    snapshotKey(fresh) !== snapshotKey(session.state);
  const table = $("#run-table");
  const runsChanged =
    table && session.state?.runs !== fresh.runs &&
    JSON.stringify(session.state?.runs) !== JSON.stringify(fresh.runs);
  session.me = user;
  session.state = fresh;
  const previous = eventView;
  if (changed) {
    render();
    refreshAppAccess();
    refreshRunPool();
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
          : ["running", "queued", "pending", "awaiting_approval"].includes(
              view.outsideRun?.status,
            ))))
  )
    void loadEvents(previous);
  if ($("#offline")) $("#offline").hidden = true;
}

export function showOffline(e) {
  if ($("#offline")) $("#offline").hidden = false;
  else {
    $("#app").innerHTML =
      `<main class="welcome"><section class="login">${logo()}<h1>Connection failed</h1><p>${esc(e.message)}</p><hr>${btn("refresh", "Try again", "refresh-cw", "primary")}</section></main>`;
    lucide.createIcons();
  }
}
