import { find, pendingRuns } from "./core/selectors.js";
import { pages } from "./core/navigation.js";
import { admin } from "./core/permissions.js";
import { session } from "./core/state.js";
import { btn, esc, icon, link, note, tag } from "./components/markup.js";
import { logo } from "./components/brand.js";
import { workflow } from "./features/workflows/detail.js";
import { runDetail } from "./features/runs/detail.js";
import { listPage } from "./pages.js";
import { $, dlg } from "./components/dom.js";
import { bindEvents } from "./features/audit/events.js";
import { filterList } from "./components/search.js";

function shell(content) {
  const pending = pendingRuns().length;
  const nav = Object.entries(pages)
    .filter(([k]) => admin() || !["users", "audit"].includes(k))
    .map(
      ([k, [text, i]]) =>
        (k === "workflows" || k === "agents"
          ? `<div class="over">${k === "agents" ? "Management" : "Automation"}</div>`
          : "") +
        `<a href="#${k}" ${session.page === k ? 'aria-current="page" class="active"' : ""}>${icon(i)}${text}${k === "approvals" && pending ? `<span class="push">${pending}</span>` : ""}</a>`,
    )
    .join("");
  return `<div class="workspace"><aside>${logo()}<nav>${nav}</nav><div class="bottom flex"><span class="avatar">${esc(session.me.username.slice(0, 2).toUpperCase())}</span><div><h3>${esc(session.me.username)}</h3><small>${esc(session.me.role)}</small></div></div></aside>
 <main><header><div class="flex">${link(session.page, pages[session.page][0], pages[session.page][1], "bare")}${session.id ? icon("chevron-right") + `#${session.id}` : ""}</div><div class="flex">${tag("Self-hosted", "", "server")}${btn("refresh", "Refresh", "refresh-cw", "bare")}${btn("logout", "Sign out", "log-out", "bare")}</div></header>
 <div id="offline" role="alert" hidden>Connection lost. Displaying the last update. Retrying…</div>
 ${content}</main></div>`;
}
function render() {
  if (!session.state) return;
  const [key, raw] = location.hash.slice(1).split("/");
  session.page =
    Object.hasOwn(pages, key) && (admin() || !["users", "audit"].includes(key))
      ? key
      : "workflows";
  session.id =
    ["runs", "workflows"].includes(session.page) && /^\d+$/.test(raw) ? Number(raw) : 0;
  document.title = `${pages[session.page][0]} · Relaydesk`;
  let html;
  if (session.page === "workflows" && session.id) {
    const f = find("workflows", session.id);
    html = f ? workflow(f) : note("Workflow not found.");
  } else if (session.page === "runs" && session.id) {
    const r = find("runs", session.id) || (session.outsideRun?.id === session.id ? session.outsideRun : null);
    html = r
      ? runDetail(r)
      : `<div id="outside" class="note">Loading run…</div>`;
  } else html = listPage();
  const scroll = $("nav")?.scrollLeft || 0;
  const focus = document.activeElement;
  const target = focus?.dataset?.action || focus?.getAttribute("href");
  // Agent heartbeats update last_seen frequently. Preserve text selection and
  // keyboard focus when a poll has not changed the visible view.
  const next = shell(html);
  if (next === session.lastMarkup && $(".workspace")) return;
  session.lastMarkup = next;
  const search = $(`#flow-search[data-page="${session.page}"]`);
  $("#app").innerHTML = next;
  bindEvents();
  if ($("#flow-search")) {
    $("#flow-search").value = search?.value || "";
    $("#flow-search").oninput = filterList;
    if (search && focus === search) $("#flow-search").focus();
    filterList();
  }
  lucide.createIcons();
  $("nav").scrollLeft = scroll;
  if (!dlg.open && target) {
    [...document.querySelectorAll("#app button,#app a")]
      .find((el) => (el.dataset.action || el.getAttribute("href")) === target)
      ?.focus({ preventScroll: true });
  }
}

export { render };
