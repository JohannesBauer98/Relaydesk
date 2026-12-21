"use strict";
const $ = (s) => document.querySelector(s);
const dlg = $("dialog");
let me = null,
  state = null,
  page = "",
  id = 0,
  step = 0;
let outsideRun = null,
  syncId = 0,
  loading = false,
  toastTimer;
const admin = () => me?.role === "admin";
const canRun = () => admin() || me?.role === "operator";
const pages = {
  workflows: ["Workflows", "workflow"],
  runs: ["Runs", "history"],
  approvals: ["Approvals", "inbox"],
  agents: ["Computers", "monitor"],
  skills: ["Skills", "blocks"],
  users: ["Users", "users"],
  audit: ["Audit log", "scroll-text"],
  settings: ["Settings", "settings-2"],
};
const roles = [
  ["operator", "Operator"],
  ["viewer", "Viewer"],
  ["admin", "Admin"],
];
const platforms = { macos: "macOS", windows: "Windows", linux: "Linux" };
const roleHelp =
  "Viewers can see workflows, inputs and results. Operators can also run and cancel jobs. Admins can manage users, change configuration and review results.";
const reviewHelp =
  "Approval applies to the returned result. It cannot stop or undo actions on the computer.";
const logo = () => `<div class="flex logo">${icon("waypoints")}Relaydesk</div>`;
// Index cross-references once per response, independent of pool size.
const indexes = new WeakMap();
function find(list, key) {
  const column = list === "power" ? "agent_id" : "id";
  const rows = state[list];
  if (!indexes.has(rows))
    indexes.set(rows, new Map(rows.map((row) => [row[column], row])));
  return indexes.get(rows).get(key);
}
const nameOf = (list, key) => find(list, key)?.name ?? `#${key}`;
const retired = (s) => s.kind != null && s.kind !== "computer";
const fmt = (s) =>
  s
    ? new Date(s).toLocaleString("en-GB", {
        dateStyle: "medium",
        timeStyle: "medium",
      })
    : "—";
const pendingRuns = () =>
  state.pending ?? state.runs.filter((r) => r.status === "pending");
const statusColors = {
  approved: "green",
  succeeded: "green",
  failed: "red",
  rejected: "red",
  cancelled: "",
  uncertain: "gold",
  pending: "gold",
  queued: "",
  running: "blue",
};
const statusName = (s) =>
  ({ pending: "Pending approval", uncertain: "Check outcome" })[s] ??
  s.charAt(0).toUpperCase() + s.slice(1);
const statusTag = (s) => tag(statusName(s), statusColors[s]);
const powerFor = (a) => state.power && find("power", a.id);
function online(a) {
  if (!a.enabled) return "Disabled";
  if (a.busy && a.online) return "Busy";
  const power = powerFor(a);
  if (powerLabel(power)) return powerLabel(power);
  if (a.online) return "Available";
  return ["off", "suspended", "transitioning"].includes(power?.status)
    ? powerState(power.status) : "Offline";
}
function computerStatus(a) {
  const label = online(a);
  return tag(label, label === "Busy" ? "blue" : label === "Available" ? "green" : "");
}
const esc = (v) =>
  String(v ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
const icon = (i) => (i ? `<i data-lucide="${i}" aria-hidden="true"></i>` : "");
const tile = (i, c = "") => `<span class="icon ${c}">${icon(i)}</span>`;
const tag = (text, c = "", i = "") =>
  `<span class="tag ${c}">${icon(i)}${esc(text)}</span>`;
const btn = (a, t, i = "", c = "") =>
  `<button type="button" class="${c}" data-action="${a}">${icon(i)}${esc(t)}</button>`;
const link = (route, t, i = "", c = "") =>
  `<a href="#${route}" class="button ${c}">${icon(i)}${esc(t)}</a>`;
const row = (i, t, s, action = "", color = "") =>
  `<div class="row">${tile(i, color)}<div><h3>${esc(t)}</h3><small>${esc(s)}</small></div>${action}</div>`;
const note = (t) => `<div class="note">${esc(t)}</div>`;
const textBlock = (t) => `<pre>${esc(t)}</pre>`;
const nameInput = (label = "Name", placeholder = "") =>
  `<label>${label}<input required name="name" maxlength="100" placeholder="${esc(placeholder)}"></label>`;
const check = (n, label, checked = false) =>
  `<label class="check"><input type="checkbox" name="${n}" ${checked ? "checked" : ""}>${esc(label)}</label>`;
const select = (n, label, options, selected = "") =>
  `<label>${label}<select name="${n}" required>${options.map(([v, t]) => `<option value="${esc(v)}" ${v === selected ? "selected" : ""}>${esc(t)}</option>`).join("")}</select></label>`;
const username = `<label>Username<input name="username" minlength="3" required autocomplete="username" autocapitalize="none" spellcheck="false" maxlength="64"></label>`;
const password = (label = "Password", n = "password", isNew = false) =>
  `<label>${label}<input name="${n}" type="password" required autocomplete="${isNew ? "new-password" : "current-password"}" ${isNew ? "minlength=12" : ""} maxlength="128"></label>`;
const primary = (t) =>
  `<button type="submit" class="primary">${esc(t)}</button>`;
const toast = (msg) => {
  clearTimeout(toastTimer);
  $("#toast").textContent = msg;
  toastTimer = setTimeout(() => ($("#toast").textContent = ""), 4500);
};
function closeModal() {
  dlg.close();
  dlg.replaceChildren();
}
function modal(title, body, actions = "") {
  dlg.innerHTML = `<div class="between"><h2 id="modal-title">${esc(title)}</h2>${btn("close", "Close", "x", "bare")}</div>${body}${actions ? `<hr><div class="flex">${actions}</div>` : ""}`;
  lucide.createIcons();
  if (!dlg.open) dlg.showModal();
  else dlg.querySelector("button")?.focus();
  dlg.scrollTop = 0;
}
function form(title, body, submit, handler, more = "") {
  modal(
    title,
    `<form>${body}<p role="alert"></p><hr><div class="buttons">${more}${btn("close", "Cancel")}${primary(submit)}</div></form>`,
  );
  bindForm($("dialog form"), handler);
}
function bindForm(el, handler) {
  el.onsubmit = async (e) => {
    e.preventDefault();
    if (el.getAttribute("aria-busy") === "true") return;
    const values = new FormData(el);
    const error = el.querySelector('[role="alert"]');
    error.textContent = "";
    el.setAttribute("aria-busy", "true");
    for (const button of el.querySelectorAll("button")) button.disabled = true;
    const close = dlg.querySelector(".between button");
    if (close) close.disabled = true;
    try {
      await handler(Object.fromEntries(values), values);
    } catch (e) {
      error.textContent = e.message;
    } finally {
      el.removeAttribute("aria-busy");
      for (const button of el.querySelectorAll("button"))
        button.disabled = false;
      if (close) close.disabled = false;
    }
  };
}
dlg.addEventListener("cancel", (e) => {
  if (dlg.querySelector('[aria-busy="true"]')) e.preventDefault();
});
dlg.addEventListener("close", () => {
  if (!dlg.open) dlg.replaceChildren();
});

async function api(path, body, method = body ? "POST" : "GET") {
  const res = await fetch("/api" + path, {
    method,
    cache: "no-store",
    credentials: "same-origin",
    headers: body
      ? { "Content-Type": "application/json", "X-Relaydesk": "1" }
      : {},
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(20000),
  });
  if (res.status === 401 && path !== "/login" && path !== "/sso/config") {
    signIn(me ? "Session expired. Please sign in again." : "");
    throw new Error("Please sign in again.");
  }
  const data = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) {
    const detail = data?.detail;
    throw new Error(
      Array.isArray(detail)
        ? detail.map((x) => `${x.loc.slice(1).join(" ")} ${x.msg}`).join(". ")
        : detail || `Request failed (${res.status})`,
    );
  }
  return data;
}
async function showSSO(container) {
  try {
    const config = await api("/sso/config");
    if (!container.isConnected || !config?.enabled) return;
    container.innerHTML = `<a href="/api/sso/start" class="button">${icon("shield-check")}Continue with ${esc(config.label || "single sign-on")}</a><small>or sign in with a local account</small>`;
    lucide.createIcons();
  } catch {
    container.textContent =
      "Could not check single sign-on. Try refreshing the page.";
  }
}
function signIn(hint = "") {
  resetEvents();
  runFilters = newRunFilters();
  listFilters.workflows = listFilters.skills = 0;
  me = null;
  state = null;
  outsideRun = null;
  lastMarkup = "";
  syncId++;
  loading = false;
  closeModal();
  if (new URLSearchParams(location.search).has("sso_error")) {
    hint =
      "Single sign-on failed. Please try again or ask an administrator to check your access.";
    history.replaceState(null, "", location.pathname + location.hash);
  }
  document.title = "Sign in · Relaydesk";
  $("#app").innerHTML =
    `<main class="welcome"><form class="login">${logo()}<h1>Sign in</h1><p>Manage your self-hosted workspace.</p><div id="sso"></div>${username}${password()}<p role="alert">${esc(hint)}</p>${primary("Sign in")}</form></main>`;
  void showSSO($("#sso"));
  lucide.createIcons();
  $("input").focus();
  bindForm($(".login"), async (data) => {
    me = await api("/login", data);
    await sync(true);
  });
}
async function sync(force = false) {
  if (loading && !force) return;
  loading = true;
  const token = ++syncId;
  try {
    const user = await api("/me");
    if (token !== syncId) return;
    const fresh = await api("/state");
    if (token !== syncId) return;
    const userChanged = me && JSON.stringify(me) !== JSON.stringify(user);
    if (userChanged) {
      resetEvents();
      runFilters = newRunFilters();
      lastMarkup = "";
      closeModal();
      outsideRun = null;
    }
    const changed =
      force || userChanged || JSON.stringify(fresh) !== JSON.stringify(state);
    const table = $("#run-table");
    const runsChanged = table && JSON.stringify(state.runs) !== JSON.stringify(fresh.runs);
    me = user;
    state = fresh;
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
            : ["running", "queued", "pending"].includes(outsideRun?.status))))
    )
      void loadEvents(previous);
    if ($("#offline")) $("#offline").hidden = true;
    if (
      page === "runs" &&
      id &&
      !find("runs", id) &&
      (force ||
        outsideRun?.id !== id ||
        ["running", "queued", "pending"].includes(outsideRun.status))
    )
      await fetchOutside(id, token);
  } catch (e) {
    if (token !== syncId) return;
    if ($("#offline")) $("#offline").hidden = false;
    else {
      $("#app").innerHTML =
        `<main class="welcome"><section class="login">${logo()}<h1>Connection failed</h1><p>${esc(e.message)}</p><hr>${btn("refresh", "Try again", "refresh-cw", "primary")}</section></main>`;
      lucide.createIcons();
    }
  } finally {
    if (token === syncId) loading = false;
  }
}
async function fetchOutside(key, token) {
  let run;
  try {
    run = await api(`/runs/${key}`);
  } catch (e) {
    if (token === syncId && page === "runs" && id === key)
      $("#outside")?.replaceChildren(e.message);
    return;
  }
  if (token !== syncId || page !== "runs" || id !== key) return;
  if (JSON.stringify(run) !== JSON.stringify(outsideRun)) {
    outsideRun = run;
    render();
  }
}
function done(message, route) {
  closeModal();
  toast(message);
  if (route && location.hash !== "#" + route) location.hash = route;
  void sync(true);
}
function shell(content) {
  const pending = pendingRuns().length;
  const nav = Object.entries(pages)
    .filter(([k]) => admin() || !["users", "audit"].includes(k))
    .map(
      ([k, [text, i]]) =>
        (k === "workflows" || k === "agents"
          ? `<div class="over">${k === "agents" ? "Management" : "Automation"}</div>`
          : "") +
        `<a href="#${k}" ${page === k ? 'aria-current="page" class="active"' : ""}>${icon(i)}${text}${k === "approvals" && pending ? `<span class="push">${pending}</span>` : ""}</a>`,
    )
    .join("");
  return `<div class="workspace"><aside>${logo()}<nav>${nav}</nav><div class="bottom flex"><span class="avatar">${esc(me.username.slice(0, 2).toUpperCase())}</span><div><h3>${esc(me.username)}</h3><small>${esc(me.role)}</small></div></div></aside>
 <main><header><div class="flex">${link(page, pages[page][0], pages[page][1], "bare")}${id ? icon("chevron-right") + `#${id}` : ""}</div><div class="flex">${tag("Self-hosted", "", "server")}${btn("refresh", "Refresh", "refresh-cw", "bare")}${btn("logout", "Sign out", "log-out", "bare")}</div></header>
 <div id="offline" role="alert" hidden>Connection lost. Displaying the last update. Retrying…</div>
 ${content}</main></div>`;
}
let lastMarkup = "";
function render() {
  if (!state) return;
  const [key, raw] = location.hash.slice(1).split("/");
  page =
    Object.hasOwn(pages, key) && (admin() || !["users", "audit"].includes(key))
      ? key
      : "workflows";
  id =
    ["runs", "workflows"].includes(page) && /^\d+$/.test(raw) ? Number(raw) : 0;
  document.title = `${pages[page][0]} · Relaydesk`;
  let html;
  if (page === "workflows" && id) {
    const f = find("workflows", id);
    html = f ? workflow(f) : note("Workflow not found.");
  } else if (page === "runs" && id) {
    const r = find("runs", id) || (outsideRun?.id === id ? outsideRun : null);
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
  if (next === lastMarkup && $(".workspace")) return;
  lastMarkup = next;
  const search = $(`#flow-search[data-page="${page}"]`);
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

const titlebar = (title, desc, actions = "") =>
  `<div class="toolbar"><div><h1>${esc(title)}</h1><p>${esc(desc)}</p></div><div class="buttons">${actions}</div></div>`;
const list = (rows) => `<div class="list">${rows}</div>`;
const empty = (iconName, title, text) => list(row(iconName, title, text));
const launch = (f) =>
  canRun() && f.enabled ? btn("launch:" + f.id, "Run", "play", "primary") : "";
const joined = (items) => items.join(" · ");
const details = (items) =>
  `<dl>${items.map(([t, v, id]) => `<dt>${esc(t)}</dt><dd${id ? ` id="${esc(id)}"` : ""}>${esc(v)}</dd>`).join("")}</dl>`;
const onOff = (status, yes = "Enabled", no = "Disabled") =>
  tag(status ? yes : no, status ? "green" : "");
function onboarding() {
  return `<div class="setup"><div class="over">Getting started</div>
 ${row("monitor", "1. Register a computer", "Pair the worker on an isolated Mac, Windows or Linux machine.", state.agents.length ? link("agents", "View computers", "check") : btn("agent", "Add computer", "plus", "primary"), "blue")}
 ${row("blocks", "2. Choose a task", "Give Computer Use instructions for a desktop task.", state.skills.length ? link("skills", "View skills", "check") : btn("skill", "Create skill", "plus", state.agents.length ? "primary" : ""), "gold")}
 ${row("workflow", "3. Connect the steps", "Choose a computer pool, then run manually or add a schedule, email rule or webhook.", btn("flow", "New workflow", "plus", state.agents.length && state.skills.length ? "primary" : ""))}
 </div>`;
}
function listPage() {
  const head = (text, actions) => titlebar(pages[page][0], text, actions);
  switch (page) {
    case "workflows": {
      const bar = head(
        "Open a workflow to manage its triggers, or edit its skill and computers.",
        admin() && state.workflows.length
          ? btn("flow", "New workflow", "plus", "primary")
          : "",
      );
      if (!state.workflows.length)
        return (
          bar +
          (admin()
            ? onboarding()
            : empty(
                "workflow",
                "No workflows yet",
                "An administrator can create your first workflow.",
              ))
        );
      return bar + workflowList();
    }
    case "runs":
      return runTable();
    case "approvals": {
      const runs = pendingRuns();
      const bar = head(
        "Up to 100 results awaiting admin review, oldest first.",
        btn("lookup", "Find by ID", "search"),
      );
      if (!runs.length)
        return (
          bar +
          empty(
            "inbox",
            "No pending results",
            "Results that need review will appear here.",
          )
        );
      return (
        bar +
        list(
          runs
            .map((r) =>
              row(
                "history",
                `#${r.id} · ${nameOf("workflows", r.workflow_id)}`,
                joined(
                  [
                    r.source,
                    r.actor,
                    r.agent_id ? nameOf("agents", r.agent_id) : "Unassigned",
                    r.last_event,
                    fmt(r.created_at),
                  ].filter(Boolean),
                ),
                statusTag(r.status) +
                  link(
                    "runs/" + r.id,
                    admin() ? "Review" : "Details",
                  ),
                "blue",
              ),
            )
            .join(""),
        )
      );
    }
    case "agents": {
      const bar = head(
        "Each computer runs one skill at a time.",
        admin() ? btn("host", "Add host", "server") + btn("agent", "Add computer", "plus", "primary") : "",
      );
      return (
        bar +
        (admin() ? '<h2 class="group-title">Workers</h2>' : "") +
        (state.agents.length
          ? computerTable("Computer", state.agents.map((a) =>
              computerRow(a, platforms[a.platform], modeBadge(a.poll_mode), computerStatus(a))))
          : empty(
              "monitor",
              "No computers registered",
              "Create a registration to get a worker token.",
            )) + hostList()
      );
    }
    case "skills": {
      const bar = head(
        "Each skill is saved as SKILL.md. Edits apply to future runs.",
        admin() ? btn("skill", "Create skill", "plus", "primary") : "",
      );
      return (
        bar +
        (state.skills.length
          ? skillList()
          : empty(
              "blocks",
              "No skills yet",
              "Choose a search task or write computer use instructions.",
            ))
      );
    }
    case "users":
      return (
        head(
          "Manage workspace access.",
          btn("user", "Add user", "user-plus", "primary"),
        ) +
        list(
          state.users
            .map((u) =>
              row(
                "user-round",
                u.username,
                joined([u.role, u.sso ? "SSO" : "Local account"]),
                onOff(u.enabled) +
                  (u.id === me.id
                    ? tag("You", "blue")
                    : btn("edit:" + u.id, "Edit")),
              ),
            )
            .join(""),
        )
      );
    case "audit":
      return (
        head(
          "Times are shown in your local time zone.",
          btn("onlyAI", "OpenAI requests") +
            `<details id="audit-export"><summary class="button">${icon("download")}Export page${icon("chevron-down")}</summary><div></div></details>`,
        ) + eventPanel()
      );
    case "settings":
      return (
        head("Account and deployment status.") +
        list(
          row(
            "user-round",
            me.username,
            joined([me.role, me.sso ? "SSO account" : "Local account"]),
            me.sso
              ? tag("Managed by provider", "blue")
              : btn("password", "Change password", "key-round"),
          ) +
            row(
              "shield-check",
              "Single sign-on",
              state.sso_enabled
                ? "Your organization’s identity provider handles sign-in. Local accounts can still sign in with a password."
                : "Use Microsoft Entra ID or another OpenID Connect provider. See docs/sso.md.",
              onOff(state.sso_enabled, "Enabled", "Not configured"),
            ) +
            mailboxStatus() +
            row(
              "cpu",
              "OpenAI",
              `Model · ${state.model}`,
              onOff(state.openai_configured, "Key configured", "Key missing") +
                (admin() ? btn("openai", "Edit settings", "settings-2") : ""),
            ) +
            row("shield-check", "Permissions", roleHelp),
        )
      );
  }
}
const listFilters = { workflows: 0, skills: 0 };
const mailboxFor = (f) =>
  state.mailboxes.find((m) => m.id === f.email?.mailbox);
const readyBoxes = () => state.mailboxes.filter((m) => m.checked_at);
const providerName = (m) =>
  m.provider === "graph" ? "Microsoft Graph" : "IMAP";
function mailSummary() {
  if (state.mailboxes.length)
    return "Waiting for a successful inbox check. See Settings.";
  return (
    state.mail_error ||
    "Set MAIL_PROVIDER or MAIL_ACCOUNTS on the server. See docs/mail.md."
  );
}
function mailboxStatus() {
  if (!state.mailboxes.length)
    return row("mail", "Mailbox connections", mailSummary());
  return state.mailboxes
    .map((m) =>
      row(
        "mail",
        m.label,
        m.error ||
          (m.checked_at ? "Last checked " + fmt(m.checked_at) : "Connecting…"),
        tag(providerName(m), m.error ? "red" : m.checked_at ? "green" : "gold"),
      ),
    )
    .join("");
}
function flowActions(f) {
  return admin()
    ? btn("editFlow:" + f.id, "Edit", "pencil") +
        `<button type="button" class="bare danger" data-action="deleteFlow:${f.id}" aria-label="Delete ${esc(f.name)}" title="Delete workflow">${icon("trash-2")}</button>`
    : "";
}
function searchableList(labels, active, total, columns, rows) {
  const counts = [total, active, total - active];
  const tabs = ["All", ...labels]
    .map((label, index) =>
      `<button data-action="filter:${index}" aria-pressed="${index === listFilters[page]}">${label} ${counts[index]}</button>`,
    )
    .join("");
  return `<section class="flow-list ${page}-list"><div class="between"><div class="flow-tabs">${tabs}</div>
    <input id="flow-search" data-page="${page}" type="search" aria-label="Search ${page}" placeholder="Search ${page}"></div>
    <div class="flow-table">
      <div role="table" aria-label="${pages[page][0]}">
        <div role="row" class="flow-row flow-head">${columns.map((label) => `<span role="columnheader">${label}</span>`).join("")}</div>
        ${rows}
      </div>
      <p id="no-flows" role="status" hidden>No matching ${page}</p>
    </div></section>`;
}
function workflowList() {
  const rows = state.workflows
    .map((f) => {
      const skill = nameOf("skills", f.skill_id);
      const mailbox = f.email
        ? mailboxFor(f)?.label || "Mailbox unavailable"
        : "";
      const online = f.agent_ids.filter(
        (k) => find("agents", k)?.online,
      ).length;
      return `<div role="row" class="flow-row" data-status="${f.enabled ? 1 : 2}" data-search="${esc(joined([f.name, skill, mailbox, triggerSummary(f)]).toLowerCase())}">
      <div role="rowheader" class="flex">${tile("workflow")}<div><a href="#workflows/${f.id}">${esc(f.name)}</a><small>${esc(skill)} · ${online}/${f.agent_ids.length} online</small></div></div>
      <div role="cell"><div class="buttons">${f.schedule ? tag("Schedule", "blue", "calendar-clock") : ""}${f.email ? tag("Email", "blue", "mail") : ""}${f.webhook ? tag("Webhook", "blue", "webhook") : ""}${!f.schedule && !f.email && !f.webhook ? tag("Manual", "", "play") : ""}</div><small>${esc(mailbox)}</small></div>
      <div role="cell">${f.last_run ? esc(fmt(f.last_run)) : "Never"}</div>
      <div role="cell">${onOff(f.enabled, "Active", "Paused")}</div>
      <div role="cell" class="buttons">${flowActions(f)}${launch(f)}</div></div>`;
    })
    .join("");
  return searchableList(
    ["Active", "Paused"],
    state.workflows.filter((f) => f.enabled).length,
    state.workflows.length,
    ["Workflow", "Triggers", "Last run", "Status", "Actions"],
    rows,
  );
}
function filterList() {
  const query = $("#flow-search").value.toLowerCase().trim();
  let visible = 0;
  for (const row of document.querySelectorAll(".flow-row[data-status]")) {
    row.hidden =
      (listFilters[page] !== 0 && Number(row.dataset.status) !== listFilters[page]) ||
      !row.dataset.search.includes(query);
    if (!row.hidden) visible++;
  }
  $("#no-flows").hidden = visible > 0;
}
function scheduleSummary(schedule, enabled) {
  if (!schedule) return "Start recurring runs in a chosen time zone.";
  const { cron, timezone, next_at } = schedule;
  if (!enabled) return joined([cron, timezone, "Paused"]);
  let next = "";
  if (next_at) {
    try {
      next = new Date(next_at).toLocaleString("en-GB", {
        timeZone: timezone,
        dateStyle: "medium",
        timeStyle: "short",
      });
    } catch {
      next = fmt(next_at) + " (browser time)";
    }
  }
  return joined([cron, timezone]) + (next ? " · Next run " + next : "");
}
function triggerSummary(f) {
  return joined(
    [
      "Manual",
      f.schedule && "Schedule",
      f.email && "Email",
      f.webhook && "Webhook",
    ].filter(Boolean),
  );
}
function triggerPanel(f) {
  const endpoint = `${location.origin}/api/hooks/${f.id}`;
  const hookActions = admin()
    ? `<div class="buttons">${f.webhook ? btn("rotatehook:" + id, "Rotate secret", "refresh-cw") + btn("hookoff:" + id, "Disable", "ban") : btn("hookon:" + id, "Enable webhook", "webhook")}</div>`
    : "";
  const mailReady = readyBoxes().length > 0;
  const box = mailboxFor(f);
  function controls(kind, label) {
    if (!admin()) return "";
    const active = f[kind];
    if (kind === "email" && !mailReady && !active)
      return link("settings", "View settings", "settings-2");
    const edit =
      kind === "email" && !mailReady
        ? ""
        : btn(
            kind + ":" + f.id,
            active ? "Edit" : "Add " + label,
            active ? "pencil" : "plus",
          );
    const remove = active
      ? btn("remove" + kind + ":" + f.id, "Remove", "trash-2", "bare")
      : "";
    return `<div class="buttons">${edit}${remove}</div>`;
  }
  const section = (
    i,
    title,
    description,
    actions = "",
    error = "",
    enabled = true,
  ) =>
    `<section class="trigger"><h3 class="flex">${icon(i)}${esc(title)}${onOff(enabled, "Enabled", "Off")}</h3><p>${esc(description)}</p>${error ? '<p class="error">' + esc(error) + "</p>" : ""}${actions}</section>`;
  const email = f.email;
  const emailDesc = email
    ? joined([
        box?.label || "Mailbox unavailable",
        "From " + email.sender,
        email.subject
          ? "Subject contains “" + email.subject + "”"
          : "Any subject",
        email.input_mode === "fixed" ? "Fixed input" : "Use subject as input",
      ])
    : mailReady
      ? "Choose an inbox and match a sender and subject."
      : mailSummary();
  return (
    '<p class="trigger-intro">Each trigger can start a run independently. Enable any combination.</p>' +
    [
      section(
        "play",
        "Manual",
        canRun()
          ? "Select Run to submit a job."
          : "Operators and admins can start a run.",
      ),
      section(
        "calendar-clock",
        "Schedule",
        scheduleSummary(f.schedule, f.enabled),
        controls("schedule", "schedule"),
        f.schedule?.error,
        !!f.schedule,
      ),
      section(
        "mail",
        "Email",
        emailDesc,
        controls("email", "email rule"),
        email?.error ||
          (email && !box ? "Select a configured mailbox." : box?.error),
        !!email,
      ),
      section(
        "webhook",
        "Signed webhook",
        f.webhook
          ? "Sign each request with a unique event ID. See scripts/trigger.py."
          : "Accept signed requests from another system.",
        (f.webhook ? textBlock(endpoint) : "") + hookActions,
        "",
        f.webhook,
      ),
    ].join("")
  );
}
const pathExamples = {
  linux: "/usr/bin/evince",
  macos: "/System/Applications/Preview.app",
  windows: "C:\\Program Files\\SumatraPDF\\SumatraPDF.exe",
};
function appName(path) {
  return path.split(/[\\/]/).pop().replace(/\.(app|exe)$/i, "");
}

function appRow(path, index) {
  const name = esc(appName(path) || path);
  const controls = index === undefined ? "" : `
    <button type="button" class="bare" data-edit="${index}" title="Edit path" aria-label="Edit ${name}">${icon("pencil")}</button>
    <button type="button" class="bare danger" data-remove="${index}" title="Remove from workflow" aria-label="Remove ${name}">${icon("trash-2")}</button>`;
  return `<div class="app-entry">
    <span class="app-initial" aria-hidden="true">${esc(Array.from(appName(path))[0])}</span>
    <div><strong>${name}</strong><code>${esc(path)}</code></div>${controls}
  </div>`;
}

function appGroup(os, paths, editable) {
  const add = editable && paths.length < 6
    ? `<button type="button" data-add aria-label="Add app for ${platforms[os]}">${icon("plus")}Add app</button>` : "";
  return `<section class="app-list" data-os="${os}">
    <div class="between"><strong>${platforms[os]} <span>${paths.length} / 6</span></strong>${add}</div>
    ${paths.map((path, i) => appRow(path, editable ? i : undefined)).join("") || "<small>Add at least one app for this platform.</small>"}
  </section>`;
}

function appSummary(f) {
  if (!f.app_paths) return note("App access follows the worker settings.");
  return `<hr><div class="between"><h3 class="flex">${icon("shield-check")} Allowed desktop apps</h3>
    ${admin() ? btn("manageApps:" + f.id, "Manage", "pencil") : ""}</div>
    ${Object.entries(f.app_paths).map(([os, paths]) => appGroup(os, paths, false)).join("")}`;
}

function appDialog(os, paths, index, removing, refresh) {
  const editor = document.createElement("dialog");
  editor.id = "app-dialog";
  editor.setAttribute("aria-labelledby", "app-title");
  const adding = index === undefined;
  const title = removing ? "Remove app?" : adding ? "Add app" : "Edit app";
  const path = paths[index] ?? "";
  editor.innerHTML = `<form>
    <div class="between"><h2 id="app-title">${title}</h2>${tag(platforms[os], "blue", "monitor")}</div>
    ${removing ? `${appRow(path)}<p>This removes access from this workflow only. The app stays installed on the computer.</p>` :
      `<label>${os === "macos" ? "App bundle path" : "Executable path"}
        <input name="path" required autofocus maxlength="1024" spellcheck="false" autocomplete="off" placeholder="${esc(pathExamples[os])}" value="${esc(path)}">
      </label>
      <small>Copy the full path from <code>--list-desktop-apps</code> on the target computer.</small>
      <p role="alert"></p>`}
    <hr><div class="buttons"><button type="button" ${removing ? "autofocus" : ""}>Cancel</button>
    <button type="submit" class="${removing ? "delete-confirm" : "primary"}">${removing ? "Remove app" : adding ? "Add app" : "Save path"}</button></div>
  </form>`;
  dlg.append(editor);
  lucide.createIcons();
  editor.onclose = () => editor.remove();
  editor.querySelector('[type=button]').onclick = () => editor.close();
  editor.querySelector("form").onsubmit = (e) => {
    e.preventDefault();
    if (removing) {
      paths.splice(index, 1);
    } else {
      const input = editor.querySelector("input");
      const value = input.value.trim();
      const win = os === "windows";
      const key = p => win ? p.toLowerCase() : p;
      const parts = win ? value.slice(3).split("\\") : value.slice(1).split("/");
      const valid = win ? /^[a-z]:\\[^<>:"/|?*]+\.exe$/i.test(value)
        : value.startsWith("/") && (os !== "macos" || value.endsWith(".app"));
      const error = editor.querySelector('[role=alert]');
      if (!valid || parts.some(p => !p || p === "." || p === ".." || p.trim() !== p || (win && p.endsWith(".")))) {
        error.textContent = "Enter a full local path such as " + pathExamples[os];
      } else if (paths.some((p, i) => i !== index && key(p) === key(value))) {
        error.textContent = "This app is already on the list.";
      } else {
        paths[index ?? paths.length] = value;
        error.textContent = "";
      }
      if (error.textContent) return input.focus();
    }
    editor.close();
    refresh();
    const group = dlg.querySelector(`[data-os="${os}"]`);
    (group.querySelector(`[data-edit="${index ?? paths.length - 1}"]`) || group.querySelector("button")).focus();
  };
  editor.showModal();
}

function workflow(f) {
  const skill = find("skills", f.skill_id);
  const machines = f.agent_ids.map((k) => find("agents", k)).filter(Boolean);
  const isActive = machines.some((a) => a.enabled && a.online);
  const panels = [
    ["Triggers", "zap", triggerSummary(f), "blue", triggerPanel(f)],
    [
      "Computer pool",
      "monitor",
      `${machines.length} registered · ${f.app_paths ? "Restricted apps" : machines.filter((a) => a.enabled && a.online).length + " online"}`,
      "",
      `<p>One available worker claims each job.</p>${machines.map((a) => row("monitor", a.name, platforms[a.platform], computerStatus(a))).join("")}${link("agents", "Manage computers", "arrow-right")}${skill && !retired(skill) ? appSummary(f) : ""}`,
    ],
    [
      "Skill",
      "blocks",
      skill?.name,
      "gold",
      `<h3>${skill && retired(skill) ? "Retired skill" : "Computer Use"}</h3>${textBlock(skill?.instructions)}${skill && !retired(skill) ? note("Model · " + state.model) : ""}`,
    ],
    [
      "Completion",
      "shield-check",
      f.require_approval ? "Request approval" : "Finish automatically",
      "green",
      details([
        ["Timeout", `${f.timeout} seconds`],
        ["Review", f.require_approval ? "Admin approval" : "None"],
      ]) + (f.require_approval ? note(reviewHelp) : ""),
    ],
  ];
  const warn = !machines.length
    ? "No computers remain. Edit the workflow to assign a computer before resuming."
    : !f.enabled
      ? "This workflow is paused."
      : !isActive
        ? "No computers in this pool are online. Jobs may wait in the queue."
        : skill && !retired(skill) && !state.openai_configured
          ? "The server needs an OpenAI API key."
          : "";
  return (
    titlebar(
      f.name,
      joined([
        `Workflow #${id}`,
        f.enabled ? "Active" : "Paused",
        `${f.timeout}s timeout`,
      ]),
      flowActions(f) +
        (admin() && machines.length
          ? btn(
              "toggle:" + id,
              f.enabled ? "Pause" : "Resume",
              f.enabled ? "pause" : "play",
            )
          : "") +
        launch(f),
    ) +
    (warn ? `<div class="warning">${esc(warn)}</div>` : "") +
    `<div class="editor"><div class="canvas"><div class="over">Workflow</div>${panels.map(([title, i, value, c], k) => `<button data-action="panel:${k}" class="node ${k === step ? "selected" : ""}" aria-pressed="${k === step}">${tile(i, c)}<span>${title}<span class="sub">${esc(value)}</span></span>${icon("chevron-right")}</button>`).join('<div class="connector"></div>')}</div>
 <section class="panel"><div class="between"><h2>${panels[step][0]}</h2><small>Step ${step + 1} of 4</small></div><hr>${panels[step][4]}</section></div>`
  );
}

const runSources = {manual:"mouse-pointer-2", schedule:"calendar-clock", webhook:"webhook", email:"mail"};
const runColumns = {id:"Run ID", workflow:"Workflow", status:"Status", source:"Source", computer:"Computer", started:"Started"};
const newRunFilters = () => ({
  page: 1, size: 10, q: "", status: "", source: "", dates: "", sort: "started", direction: "desc",
});
let runFilters = newRunFilters();

function runTable() {
  const filter = (name, label, symbol, options) =>
    `<label class="run-filter">${icon(symbol)}<select name="${name}" aria-label="${label}">
      <option value="">All ${label}</option>
      ${options.map(([value,text]) => `<option value="${value}">${text}</option>`).join("")}
    </select>${icon("chevron-down")}</label>`;
  const choices = obj => Object.keys(obj).map(key => [key, statusName(key)]);
  return `<div class="toolbar"><h1>Runs</h1><small class="flex">${icon("clock")}Times shown in your local time zone</small></div>
    <div id="run-table" class="list">
      <div class="run-tools flex">
        <label class="run-filter">${icon("search")}<input type="search" id="run-search" name="q" maxlength="200"
          aria-label="Search runs" placeholder="Search by run ID, workflow, computer or user…"></label>
        ${filter("status","statuses","circle-dot",choices(statusColors))}
        ${filter("source","sources","zap",choices(runSources))}
        ${filter("dates","dates","calendar-days",[[1,"Today"],[7,"Last 7 days"],[30,"Last 30 days"],[90,"Last 90 days"]])}
      </div>
      <div id="run-results" aria-live="polite">${note("Loading runs…")}</div>
    </div>`;
}

function runPages(page, count) {
  const button = (n, text, label) =>
    `<button data-page="${n}" aria-label="${label}" ${n === page ? 'aria-current="page"' : ""}
      ${n < 1 || n > count ? "disabled" : ""}>${text}</button>`;
  let html = button(page - 1, icon("chevron-left"), "Previous page");
  const start = Math.max(1, Math.min(page - 1, count - 2));
  if (start > 1) html += button(1, 1, "Page 1");
  if (start > 2) html += "…";
  const end = Math.min(count, start + 2);
  for (let i = start; i <= end; i++) html += button(i, i, "Page " + i);
  if (end < count - 1) html += "…";
  if (end < count) html += button(count, count, "Page " + count);
  return html + button(page + 1, icon("chevron-right"), "Next page");
}

function runResults({rows, total}) {
  const {page, size, sort, direction} = runFilters;
  const offset = (page - 1) * size;
  const headers = Object.entries(runColumns).map(([key,title]) => {
    const active = sort === key;
    const arrow = direction === "asc" ? "arrow-up" : "arrow-down";
    return `<th ${active ? 'aria-sort="' + direction + 'ending"' : ""}>
      <button data-sort="${key}">${title}${active ? icon(arrow) : ""}</button></th>`;
  });
  const body = rows.map(r => `<tr>
    <td>#${r.id}</td><td>${esc(r.workflow)}</td><td>${statusTag(r.status)}</td>
    <td><span class="flex">${icon(runSources[r.source])}${esc(statusName(r.source))}</span></td>
    <td><span class="flex">${icon("monitor")}${esc(r.computer ?? "Unassigned")}</span></td>
    <td>${r.started_at ? fmt(r.started_at) : "Created " + fmt(r.created_at)}</td>
    <td><a class="flex" href="#runs/${r.id}">Details ${icon("chevron-right")}</a></td>
  </tr>`).join("");
  return `<div class="run-scroll"><table aria-label="Runs">
    <thead><tr>${headers.join("")}<th aria-label="Details"></th></tr></thead>
    <tbody>${body}</tbody></table></div>
    ${total ? "" : note("No matching runs.")}
    <footer class="flex"><span>${total ? offset + 1 : 0}–${offset + rows.length} of ${total.toLocaleString("en-US")} runs</span>
      <label class="flex">Rows per page<select name="size">
        ${[10,25,50,100,250].map(n => `<option ${n === size ? "selected" : ""}>${n}</option>`).join("")}
      </select></label>
      <div class="flex run-pages">${runPages(page, Math.ceil(total / size))}</div>
    </footer>`;
}

function bindRunTable(table) {
  const filters = runFilters, results = $("#run-results");
  let generation = 0, timer, markup, lastLoad = 0;
  async function load() {
    clearTimeout(timer);
    lastLoad = Date.now();
    const request = ++generation;
    const {dates, ...params} = filters;
    if (dates) {
      const midnight = new Date();
      midnight.setHours(0,0,0,0);
      midnight.setDate(midnight.getDate() + 1);
      params.until = midnight.toISOString();
      midnight.setDate(midnight.getDate() - Number(dates));
      params.since = midnight.toISOString();
    }
    for (const key of Object.keys(params)) if (!params[key]) delete params[key];
    try {
      const data = await api("/runs?" + new URLSearchParams(params));
      if (!table.isConnected || request !== generation) return;
      const last = Math.max(1, Math.ceil(data.total / filters.size));
      if (filters.page > last) {
        filters.page = last;
        return load();
      }
      const next = runResults(data);
      if (markup === next) return;
      const active = document.activeElement;
      const focus = active.matches("#run-results button, #run-results select") &&
        (active.getAttribute("aria-label") ? `[aria-label="${active.getAttribute("aria-label")}"]` :
          active.dataset.sort ? `[data-sort="${active.dataset.sort}"]` : '[name="size"]');
      markup = results.innerHTML = next;
      lucide.createIcons();
      if (focus) results.querySelector(focus)?.focus({preventScroll:true});
    } catch (e) {
      if (request !== generation || !table.isConnected) return;
      markup = null;
      results.innerHTML = note(e.message) + '<button data-retry>Try again</button>';
    }
  }
  for (const el of table.querySelectorAll("[name]")) el.value = filters[el.name];
  $("#run-search").oninput = e => {
    filters.q = e.target.value;
    filters.page = 1;
    generation++;
    clearTimeout(timer);
    timer = setTimeout(() => { if (table.isConnected) load(); }, 250);
  };
  table.onchange = ({target}) => {
    if (target.tagName !== "SELECT") return;
    filters[target.name] = target.name === "size" ? Number(target.value) : target.value;
    filters.page = 1;
    load();
  };
  table.onclick = e => {
    const button = e.target.closest("button");
    if (!button) return;
    const {sort, page} = button.dataset;
    if (sort) {
      filters.direction = filters.sort === sort && filters.direction === "asc" ? "desc" : "asc";
      filters.sort = sort;
      filters.page = 1;
    } else if (page) {
      filters.page = Number(page);
      if (table.getBoundingClientRect().top < 0) table.scrollIntoView();
    }
    load();
  };
  // Check older pages periodically without repeating searches on every heartbeat.
  table.refresh = force => {
    if (force || Date.now() - lastLoad >= 30000) load();
  };
  load();
}

let eventView = null;
function resetEvents() {
  clearTimeout(eventView?.timer);
  eventView = null;
}
function eventPanel(run) {
  const key = run ? "run/" + run.id : location.hash;
  if (eventView?.key !== key) {
    const params = new URLSearchParams();
    const rid = location.hash.match(/^#audit\/(\d+)$/)?.[1];
    if (!run && rid) params.set("run_id", rid);
    eventView = { key, run: run?.id, params };
    void loadEvents(eventView);
  }
  const history = '<div id="history" aria-live="polite"></div>';
  if (run) return `<article class="events"><h2>Timeline</h2>${history}</article>`;
  const actors = new Set([
    "system",
    ...state.users.map((u) => u.username),
    ...state.agents.map((a) => "agent:" + a.id),
  ]);
  const outcomes = [
    "succeeded", "failed", "started", "requested", "skipped", "cancelled",
    "uncertain", "rejected", "pending", "queued", "approved",
  ];
  return `<article class="events audit">
    <div class="flex"><h2>Event history</h2><span id="event-count"></span></div>
    <form id="filters" autocomplete="off">
      <div class="audit-bar">
        <label>${icon("search")}<input type="search" name="q" maxlength="200" placeholder="Search events or IDs" aria-label="Search events or IDs"></label>
        <label>${icon("calendar")}<select name="range" aria-label="Time range">
          <option value="">All time</option><option value="24">Last 24 hours</option>
          <option value="168">Last 7 days</option><option value="720">Last 30 days</option>
          <option value="custom">Custom range</option></select>${icon("chevron-down")}</label>
        <label>${icon("user-round")}<input name="actor" list="actors" maxlength="200" placeholder="Actor" aria-label="Actor"><datalist id="actors">${[...actors].map(a => `<option value="${esc(a)}"></option>`).join("")}</datalist>${icon("chevron-down")}</label>
        <label>${icon("circle-check")}<select name="outcome" aria-label="Outcome">
          <option value="">Outcome</option>${outcomes.map(o => `<option value="${o}">${statusName(o)}</option>`).join("")}</select>${icon("chevron-down")}</label>
        <button type="button" class="primary" aria-expanded="false" aria-controls="advanced">${icon("sliders-horizontal")}More filters</button>
      </div>
      <div id="dates" hidden>
        <label>From<input type="datetime-local" name="since"></label>
        <label>Until (exclusive)<input type="datetime-local" name="until"></label>
      </div>
      <div id="advanced" hidden>
        <label>Event prefix<input name="action" maxlength="200"></label>
        ${["run_id","workflow_id","agent_id"].map(k => `<label>${filterLabels[k]}<input name="${k}" type="number" min="1"></label>`).join("")}
      </div>
      <div id="chips"></div>
    </form>${history}</article>`;
}
const filterLabels = {
  q: "Search", actor: "Actor", action: "Event prefix",
  run_id: "Run ID", workflow_id: "Workflow ID", agent_id: "Computer ID",
  outcome: "Outcome", since: "From", until: "Until",
};

function bindFilters(form, v) {
  const fields = form.elements;
  for (const [name, value] of v.params) {
    if (fields.namedItem(name)) fields.namedItem(name).value = value;
  }
  fields.range.value = v.range || "";
  const more = form.querySelector("[aria-controls]");
  more.onclick = () => {
    const panel = $("#advanced");
    panel.hidden = !panel.hidden;
    more.setAttribute("aria-expanded", String(!panel.hidden));
  };
  function chips() {
    $("#dates").hidden = v.range !== "custom";
    const items = Object.entries(filterLabels).filter(([k]) => v.params.has(k));
    $("#chips").innerHTML = items.map(([k, label]) => {
      const value = v.params.get(k);
      const display = k === "since" || k === "until" ? value.replace("T", " ") : value;
      const text = label + ": " + (k === "outcome" ? statusName(value) : display);
      return `<button type="button" data-remove="${k}" aria-label="Remove ${esc(text)}"><span>${esc(text)}</span> ×</button>`;
    }).join("") + (items.length || v.range ? btn("clearEvents", "Clear all", "", "bare") : "");
    $('[data-action="onlyAI"]').textContent = v.params.get("action") === "openai." ? "All events" : "OpenAI requests";
  }
  chips();
  function update(delay) {
    clearTimeout(v.timer);
    v.range = fields.range.value;
    if (v.range !== "custom") fields.since.value = fields.until.value = "";
    v.params = new URLSearchParams([...new FormData(form)].filter(([k, val]) => k !== "range" && val));
    chips();
    v.version = null;
    v.rows = null;
    fields.until.setCustomValidity(fields.since.value && fields.until.value && fields.since.value >= fields.until.value
      ? "Until must be later than From." : "");
    v.invalid = !form.checkValidity();
    v.error = v.invalid ? "Check the filter values and time range." : null;
    paintEvents();
    if (!v.error) v.timer = setTimeout(() => loadEvents(v), delay);
  }
  $("#chips").onclick = (e) => {
    const key = e.target.closest("[data-remove]")?.dataset.remove;
    if (!key) return;
    fields.namedItem(key).value = "";
    update(0);
    ($("#chips button") || fields.q).focus();
  };
  form.oninput = (e) => update(e.target.tagName === "SELECT" ? 0 : 300);
  form.onsubmit = (e) => {
    e.preventDefault();
    update(0);
  };
}
async function loadEvents(v) {
  if (v.invalid) return;
  clearTimeout(v.timer);
  const version = Symbol();
  v.version = version;
  const params = new URLSearchParams(v.params);
  // Keep the relative time boundary fixed while paging through older results.
  if (Number(v.range) && !params.has("before"))
    v.start = new Date(Date.now() - Number(v.range) * 3600000).toISOString();
  for (const key of ["since", "until"])
    if (params.has(key))
      params.set(key, new Date(params.get(key)).toISOString());
  if (Number(v.range)) params.set("since", v.start);
  try {
    const rows = await api(
      v.run ? "/runs/" + v.run + "/events" : "/audit?" + params,
    );
    if (v !== eventView || v.version !== version) return;
    v.rows = rows;
    v.error = null;
    v.applied = params;
  } catch (e) {
    if (v !== eventView || v.version !== version) return;
    v.error = e.message;
  }
  paintEvents();
}
function formatCost(usd) {
  if (usd == null) return "—";
  return usd > 0 && usd < 0.0001 ? "<$0.0001" : "$" + usd.toFixed(4);
}
function requestCost(event) {
  const cost = event.details?.estimated_cost_usd;
  return cost ? cost.input + cost.output : null;
}
function runCost(events, requests) {
  const calls = events.filter((e) =>
    ["openai.completed", "openai.failed"].includes(e.action),
  );
  // Never present a partial total for interrupted or unpriced calls.
  if (!requests || calls.length !== requests) return null;
  const costs = calls.map(requestCost);
  return costs.includes(null) ? null : costs.reduce((sum, cost) => sum + cost, 0);
}
function eventRow(e) {
  const d = e.details || {};
  const label = e.action.startsWith("openai.")
    ? "OpenAI · " + e.action.split(".")[1]
    : e.action;
  const summary = [
    d.step && "Step " + d.step + (d.index ? "." + d.index : ""),
    d.kind,
    d.endpoint,
    d.model,
    d.http_status && "HTTP " + d.http_status,
    d.duration_ms != null ? `${d.duration_ms} ms` : "",
    d.total_tokens != null ? `${d.total_tokens} tokens` : "",
    d.estimated_cost_usd && formatCost(requestCost(e)),
    d.actions?.join(", "),
  ].filter(Boolean);
  const heading = page === "audit"
    ? `<b>${esc(label)}</b><span>${e.outcome ? statusTag(e.outcome) : "—"}</span>
       <span>${esc(e.actor)}</span><span>${e.run_id ? "#" + esc(e.run_id) : "—"}</span>
       <time>${fmt(e.created_at)}</time>${icon("chevron-right")}`
    : `<b>${esc(label)}</b> ${e.outcome ? statusTag(e.outcome) : ""}
 <small>${esc(joined(["#" + e.id, fmt(e.created_at), e.actor, e.run_id ? "Run #" + e.run_id : e.target]))}</small>
 ${summary.length ? "<span>" + esc(joined(summary)) + "</span>" : ""}`;
  return `<details data-event="${e.id}"><summary>${heading}</summary>
 ${details([
   ...(page === "audit" ? [["Event ID", e.id]] : []),
   ["Recorded (UTC)", new Date(e.created_at).toISOString()],
   ["Target", e.target],
   ...(e.workflow_id ? [["Workflow ID", e.workflow_id]] : []),
   ...(e.agent_id && !d.agent_id ? [["Computer ID", e.agent_id]] : []),
   ["Request ID", e.request_id || "—"],
   ...(d.estimated_cost_usd ? [
     ["Estimated input cost", formatCost(d.estimated_cost_usd.input)],
     ["Estimated output cost", formatCost(d.estimated_cost_usd.output)],
   ] : []),
   ...Object.entries(d)
     .filter(([k]) => !["request_preview", "estimated_cost_usd"].includes(k))
     .map(([k, v]) => [
       k.replaceAll("_", " "),
       typeof v === "object" ? JSON.stringify(v) : String(v),
     ]),
 ])}
 ${d.request_preview ? "<h3>OpenAI request · redacted preview</h3>" + textBlock(JSON.stringify(d.request_preview, null, 2)) : ""}
 ${page === "audit" && e.run_id ? link("runs/" + e.run_id, "Open run #" + e.run_id) : ""}</details>`;
}
function paintEvents() {
  const el = $("#history"),
    v = eventView;
  if (!el || !v) return;
  if (v.run) {
    $("#run-cost").textContent = "—";
  } else {
    $("#event-count").textContent = v.rows && !v.error ? v.rows.length + (v.rows.length === 1 ? " event" : " events") : "";
    const menu = $("#audit-export");
    menu.hidden = !v.rows?.length || !!v.error;
    if (menu.hidden) menu.open = false;
  }
  if (v.error) {
    el.innerHTML = note(v.error);
    return;
  }
  if (!v.rows) {
    el.textContent = "Loading events…";
    return;
  }
  const open = new Set(
    [...el.querySelectorAll("details[open]")].map((d) => d.dataset.event),
  );
  const rows = v.rows,
    ai = rows.filter((e) => e.action.startsWith("openai."));
  const requests = ai.filter((e) => e.action === "openai.requested").length;
  if (v.run) $("#run-cost").textContent = formatCost(runCost(ai, requests));
  const controls = btn("onlyAI", v.ai ? "All events" : "OpenAI requests");
  if (!v.run && rows.length) {
    const params = new URLSearchParams(v.applied);
    params.set("before", String(rows[0].id + 1));
    $("#audit-export div").innerHTML = ["csv", "json"]
      .map(
        (f) =>
          `<a class="button" download href="/api/audit?${esc(params.toString())}&amp;export=${f}">${f.toUpperCase()}</a>`,
      )
      .join("");
  }
  const events = v.run && v.ai ? ai : rows;
  const lastAction = rows.findLast((e) => e.action.startsWith("action."));
  const caution =
    v.run && lastAction?.action === "action.started"
      ? note(
          "Action started without a completion receipt. Check the target before retrying.",
        )
      : "";
  el.innerHTML =
    (v.run
      ? `<div class="between"><small>${requests} OpenAI request${requests === 1 ? "" : "s"}</small><div class="buttons">${controls}</div></div>`
      : rows.length ? `<div class="audit-header">Event<span>Outcome</span><span>Actor</span><span>Run</span><span>Local time ↓</span></div>` : "") +
    caution +
    (events.map(eventRow).join("") || note("No matching events recorded.")) +
    (!v.run && rows.length === 200 ? btn("older", "Older events") : "") +
    (!v.run && v.params.has("before") ? btn("newest", "Newest events") : "");
  if (!v.run) lucide.createIcons();
  el.querySelectorAll("details").forEach(
    (d) => (d.open = open.has(d.dataset.event)),
  );
}
function bindEvents() {
  const v = eventView,
    form = $("#filters");
  if (form && v) bindFilters(form, v);
  paintEvents();
  const table = $("#run-table");
  if (table) bindRunTable(table);
}

function runDetail(r) {
  const active = ["queued", "running"].includes(r.status);
  const actions =
    active && canRun()
      ? btn("cancel:" + id, "Cancel run", "circle-stop")
      : r.status === "pending" && admin()
        ? btn("reject:" + id, "Reject", "x") +
          btn("approve:" + id, "Approve", "check", "primary")
        : "";
  return (
    titlebar(
      "Run #" + id,
      nameOf("workflows", r.workflow_id),
      statusTag(r.status) +
        actions +
        (admin() ? link("audit/" + r.id, "Audit log", "scroll-text") : ""),
    ) +
    `<section class="run"><article>${preparingRun(r)}<div class="between"><h2>Input</h2>${find("workflows", r.workflow_id) ? link("workflows/" + r.workflow_id, "Workflow", "workflow", "bare") : tag("Deleted workflow")}</div>${textBlock(r.input)}
 <hr><h2>Result</h2>${r.result ? textBlock(r.result) : `<p>${active ? "Waiting for a result. This view updates automatically." : "No result received."}</p>`}
 ${r.error ? `<h3 class="error">Error</h3>${textBlock(r.error)}` : ""}
 ${r.status === "pending" ? note(reviewHelp) : ""}
 ${r.status === "uncertain" ? note("Check the target system for changes before you retry. This job will not run again automatically.") : ""}
 </article>
 <article><h2>Run details</h2>${details([
   ["Source", r.source],
   ["Actor", r.actor],
   ["Computer", r.agent_id ? nameOf("agents", r.agent_id) : "Unassigned"],
   ["Created", fmt(r.created_at)],
   ["Started", fmt(r.started_at)],
   ["Finished", fmt(r.finished_at)],
   ["Estimated API cost", "—", "run-cost"],
 ])}</article></section>` +
    eventPanel(r)
  );
}

function userForm(user) {
  const body =
    (user
      ? note(user.username)
      : username +
        "<small>Use 3–64 letters, numbers, dots, underscores or hyphens.</small>" +
        password("Initial password (12–128 characters)", "password", true)) +
    select("role", "Role", roles, user?.role) +
    (user ? check("enabled", "Account enabled", user.enabled) : "") +
    note(roleHelp);
  form(
    user ? "Edit user" : "Add user",
    body,
    user ? "Save changes" : "Create user",
    async (d) => {
      if (user)
        await api(
          `/users/${user.id}`,
          { role: d.role, enabled: !!d.enabled },
          "PATCH",
        );
      else await api("/users", d);
      done(user ? "User updated" : "User created", "users");
    },
  );
}
function openaiForm() {
  const { model, openai_models, openai_revision, openai_configured, openai_key_suffix } = state;
  form(
    "OpenAI settings",
    select("model", "Default model", openai_models.map(m => [m, m]), model) +
      `<small>Applies to new runs across all workflows. Existing runs keep their model.</small>
       <hr>
       ${openai_configured ? `<div class="between">
         <div><h3>API key</h3><small>•••• •••• ${esc(openai_key_suffix)}</small></div>
         <button type="button" id="replace-key">Replace key</button>
       </div>` : ""}
       <label id="key-field" ${openai_configured ? "hidden" : ""}>
         ${openai_configured ? "New API key" : "API key"}
         <input name="api_key" type="password" placeholder="sk-…" autocomplete="off"
           spellcheck="false" minlength="12" maxlength="512" required ${openai_configured ? "disabled" : ""}>
       </label>
       ${note("Saving checks model access with OpenAI. Relaydesk encrypts your key on the server and never sends it to workers.")}`,
    "Save changes",
    async data => {
      const submit = dlg.querySelector("[type=submit]");
      submit.textContent = "Checking access…";
      try {
        await api("/settings/openai", { ...data, revision: openai_revision }, "PUT");
      } finally {
        submit.textContent = "Save changes";
      }
      closeModal();
      await sync(true);
      toast("OpenAI settings saved");
    },
  );
  const input = $("#key-field input");
  const toggle = $("#replace-key");
  if (toggle) toggle.onclick = () => {
    input.value = "";
    input.disabled = !input.disabled;
    $("#key-field").hidden = input.disabled;
    toggle.textContent = input.disabled ? "Replace key" : "Keep current key";
    if (!input.disabled) input.focus();
  };
}

function passwordForm() {
  form(
    "Change password",
    password("Current password", "current") +
      password("New password (12–128 characters)", "password", true),
    "Change password",
    async (d) => {
      await api("/password", d);
      done("Password changed");
    },
  );
}
function secret(title, label, value, body) {
  modal(
    title,
    `<p>This is the only time this value is shown. Store it securely before closing.</p><label>${label}<input class="secret" readonly autocomplete="off" spellcheck="false" value="${esc(value)}"></label><div class="flex">${btn("copy", "Copy", "copy")}<small id="copied" role="status"></small></div>${body}`,
    btn("close", "Done", "check", "primary"),
  );
  void sync(true);
}
function pairing(a, expanded = true) {
  const py =
    a.platform === "windows"
      ? ".venv-agent\\Scripts\\python.exe"
      : ".venv-agent/bin/python";
  const tokenPath =
    a.platform === "windows"
      ? ".relaydesk\\agent.token"
      : ".relaydesk/agent.token";
  const command = `${py} -m agent --url ${location.origin} --token-file ${tokenPath}`;
  return `<hr><details class="pairing" ${expanded ? "open" : ""}>
    <summary>Connect ${esc(a.name)}</summary>
    <ol>
      <li>Install the worker on this computer using <code>agent/README.md</code>.</li>
      <li>Save the token in <code>${esc(tokenPath)}</code>. Only the worker account should have access.</li>
      <li>Choose one desktop command below from the project directory. For remote computers, use the server’s HTTPS URL.</li>
    </ol>
    <details>
      <summary>Managed desktop apps</summary>
      <p>Share supported app paths with administrators. Approve apps here after connecting and list them in each workflow.</p>
      ${textBlock(command + " --managed-apps")}
    </details>
    <details>
      <summary>Desktop apps</summary>
      <p>Use a dedicated, unlocked ${a.platform === "linux" ? "X11 " : ""}session. <strong>OpenAI receives screenshots of the entire screen.</strong></p>
      <p>Skills can open and switch between supported apps detected at startup.</p>
      ${textBlock(command + " --desktop")}
      <p>Preview the detected apps locally</p>
      ${textBlock(py + " -m agent --list-desktop-apps")}
    </details>
  </details>`;
}
const providers = {
  parallels: "Parallels Desktop", hyperv: "Hyper-V", proxmox: "Proxmox VE",
  vsphere: "VMware vSphere", azure: "Microsoft Azure", aws: "AWS EC2",
  wol: "Wake-on-LAN", redfish: "Redfish", ipmi: "IPMI", tart: "Tart", libvirt: "libvirt",
};
const powerProvider = (code) => Object.hasOwn(providers, code) ? providers[code] : code;
const hostStatus = (h) => !h.enabled ? "Disabled" : h.online ? "Online" : "Offline";
const hostTag = (h) => tag(hostStatus(h), h.enabled && h.online ? "green" : "");
const desktopModes = {
  managed: ["Managed desktop apps", "shield-check"],
  desktop: ["Desktop apps", "panels-top-left"],
};
function modeBadge(mode) {
  const known = Object.hasOwn(desktopModes, mode);
  const [label, symbol] = known ? desktopModes[mode] : ["Not reported", "circle-help"];
  return `<span class="desktop-mode ${known ? mode : ""}">${icon(symbol)}${label}</span>`;
}
function computerTable(name, rows, host = false) {
  return `<section class="flow-list"><div class="flow-table computer-table${host ? " host-table" : ""}">
    <div class="flow-row flow-head"><span>${name}</span><span>Desktop mode</span>${host ? "<span>Power control</span>" : ""}<span>Last seen</span><span>Status</span><span>Actions</span></div>
    ${rows.join("")}</div></section>`;
}
function computerRow(item, subtitle, modes, status, power = "") {
  const type = power ? "Host" : "Computer";
  const action = admin() ? btn("edit" + type + ":" + item.id, "Edit", "pencil")
    : btn("viewComputer:" + item.id, "View");
  return `<div class="flow-row">
    <div class="flex">${power ? tile("server") : tile("monitor", "blue")}<div><strong>${esc(item.name)}</strong><small>${esc(subtitle)}</small></div></div>
    <div class="mode-cell">${modes}</div>${power ? `<div class="provider-cell">${power}</div>` : ""}
    <div class="last-seen">${esc(fmt(item.last_seen))}</div><div>${status}</div><div class="buttons">${action}</div></div>`;
}
function linkedComputers(h) {
  return state.power.filter(p => p.host_id === h.id).map(p => find("agents", p.agent_id)).filter(Boolean);
}
function hostList() {
  if (!admin()) return "";
  const hosts = state.hosts || [];
  return '<h2 class="group-title">Host agents</h2>' +
    (hosts.length ? computerTable("Host", hosts.map(h => {
      const linked = linkedComputers(h);
      const modes = [...new Set(linked.map(a => a.poll_mode))].map(modeBadge).join("");
      const power = [...new Set(h.targets.map(t => t.provider))].map(code =>
        `<span class="flex">${icon("power")}${esc(powerProvider(code))}</span>`).join("");
      return computerRow(h, linked.length + (linked.length === 1 ? " linked computer" : " linked computers"),
        modes || "No linked computers", hostTag(h), power || "No targets");
    }), true) : empty("server", "No hosts connected",
      "Add a host to start virtual machines or wake physical computers on demand."));
}
function moreActions(type, item, controls, canDelete = true) {
  return `<details class="more-actions"><summary aria-label="More actions">${icon("ellipsis")}<span>More actions</span></summary>
    <div>${btn("view" + type + ":" + item.id, "View details", "info")}${controls}
    ${canDelete ? btn("delete" + type + ":" + item.id, "Delete", "trash-2", "danger") : ""}</div></details>`;
}
const numericField = (name, title, min, max, value) =>
  `<label>${esc(title)}<input name="${name}" type="number" min="${min}" max="${max}" value="${esc(value)}" required></label>`;
const hostExample = (provider) => {
  const uuid = "00000000-0000-4000-8000-000000000001";
  const config = {
    parallels: { uuid }, hyperv: { uuid }, libvirt: { uuid },
    redfish: {host: "bmc.example.com", system: "System.Embedded.1", credentials_env: "BMC_LOGIN"},
    ipmi: {host: "ipmi.example.com", username: "relaydesk", password_env: "BMC_PASSWORD"},
    wol: { mac: "02:00:00:00:00:01", broadcast: "192.168.1.255" },
    azure: { subscription: uuid, group: "workers", name: "office" },
    aws: { region: "eu-central-1", instance: "i-0123456789abcdef0" },
    tart: { name: "office" },
    proxmox: { host: "pve.example.org", node: "node1", vmid: "101", token_env: "PVE_TOKEN" },
    vsphere: { host: "vcenter.example.org", vm: "vm-123", credentials_env: "VCENTER_AUTH" },
  }[provider];
  return JSON.stringify({ targets: { office: { provider, ...config } } }, null, 2);
};
function hostSetup(token, provider = "parallels") {
  const body =
    '<hr><h3>Set up the host</h3><p>On an always-on computer, save the token in host.token with access restricted to the host agent (chmod 600 host.token on macOS and Linux). Keep provider credentials on the host.</p>' +
    select("example", "Provider example", Object.entries(providers), provider) +
    '<p>Replace the sample values in host.json. Add a unique key per target. See docs/providers.md for prerequisites.</p>' +
    '<pre id="host-example"></pre>' +
    '<p>Run from the project directory. Use an HTTPS server URL for remote hosts.</p>' +
    textBlock(`python3 -m host --url ${location.origin} --token-file host.token --config host.json`) +
    '<p>Once connected, open Edit → Power management on a worker to assign its target.</p>';
  if (token) secret("Connect host agent", "Host token", token, body);
  else modal("Host setup", body);
  const example = dlg.querySelector("[name=example]");
  example.onchange = () => $("#host-example").textContent = hostExample(example.value);
  example.onchange();
}
function hostForm(h, readOnly = false) {
  const fields = (h ? row("server", h.name, "Last seen " + fmt(h.last_seen), hostTag(h)) :
    nameInput("Host name", "Mac mini 01") + select("example", "First provider", Object.entries(providers))) +
    '<div class="power-fields">' +
    numericField("max_starts", "Concurrent starts", 1, 100, h?.max_starts ?? 1) +
    numericField("max_running", "Running machines", 1, 1000, h?.max_running ?? 1) +
    "</div>";
  const targets = h ? (h.targets.map((t) => row("monitor", t.key, powerProvider(t.provider),
      tag(powerState(t.status)), "blue")).join("") || "<p>Waiting for the host to report targets.</p>") : "";
  if (readOnly) {
    modal("View host", fields + "<hr><h3>Approved targets</h3>" + targets);
    for (const input of dlg.querySelectorAll("input")) input.readOnly = true;
    return;
  }
  const linked = h ? linkedComputers(h) : [];
  const linkedRows = linked.map(a =>
    setting("editComputer:" + a.id, "monitor", a.name, modeBadge(a.poll_mode))).join("");
  const modes = h ? '<h3>Desktop mode</h3>' + (linkedRows ?
    `<small>Each linked computer reports its own mode. The host manages power.</small>
    <div class="agent-settings">${linkedRows}</div>` : "<p>No linked computers</p>") : "";
  form(h ? "Edit host" : "Add host",
    fields + modes + (h ? `<details class="pairing"><summary>Approved targets (${h.targets.length})</summary>${targets}</details>` :
      note("The provider selection opens a setup example after registration. You can combine providers in the local host configuration.")),
    h ? "Save changes" : "Create host token",
    async (d) => {
      const limits = {max_starts: Number(d.max_starts), max_running: Number(d.max_running)};
      if (limits.max_starts > limits.max_running)
        throw new Error("Concurrent starts cannot exceed running machines.");
      if (h) {
        await api(`/hosts/${h.id}/limits`, limits);
        return done("Host limits saved");
      }
      hostSetup((await api("/hosts", {name: d.name, ...limits})).token, d.example);
    }, h ? moreActions("Host", h, btn("hostSetup", "Setup guide", "book-open") +
      btn("rotateHost:" + h.id, "Rotate token", "refresh-cw") +
      btn("enableHost:" + h.id, h.enabled ? "Disable host" : "Enable host", h.enabled ? "ban" : "check"),
      !state.power.some(p => p.host_id === h.id)) : "");
}
function changeHost(h, rotate) {
  const title = rotate ? "Rotate host token" : h.enabled ? "Disable host" : "Enable host";
  form(title, note(h.name + (rotate
    ? " will lose access until you install the new token."
    : h.enabled ? " will no longer receive power requests." : " will be able to manage linked computers again.")),
    title, async () => {
      if (rotate) return hostSetup((await api(`/hosts/${h.id}/rotate`, {})).token);
      await api(`/hosts/${h.id}/enabled`, {enabled: !h.enabled});
      done(h.enabled ? "Host disabled" : "Host enabled");
    });
}
const powerState = (status) => ({
  off: "Powered off", suspended: "Suspended", running: "Running",
  transitioning: "Changing power state",
})[status] || "Unknown";
function powerLabel(p) {
  if (!p) return "";
  const phase = {
    starting: "Starting", stopping: "Stopping", failed: "Power request failed",
    timeout: "Power request timed out", offline: "Host offline",
  }[p.phase];
  return phase || ({
    locked: "Desktop locked", unavailable: "Worker unavailable", app_missing: "App missing",
  })[p.readiness] || (p.phase === "waiting" ? "Waiting for worker" : "");
}
function preparingRun(r) {
  if (r.status !== "queued") return "";
  const p = state.power?.find((item) => item.run_id === r.id);
  if (!p) return "";
  return '<h2>Preparing computer</h2>' +
    row("monitor", nameOf("agents", p.agent_id), powerState(p.status),
      tag(powerLabel(p) || "Waiting for worker", "blue"), "blue") + "<hr>";
}
function powerForm(a) {
  const current = powerFor(a);
  const unlink = current ? btn("unlink:" + a.id, "Unlink target") : "";
  const assigned = new Set((state.power || [])
    .filter((p) => p.agent_id !== a.id)
    .map((p) => p.host_id + "/" + p.target));
  const hosts = (state.hosts || [])
    .filter((h) => h.enabled)
    .map((h) => ({
      ...h,
      targets: h.targets.filter((t) => !assigned.has(h.id + "/" + t.key)),
    }))
    .filter((h) => h.targets.length);
  if (!hosts.length || (current && !hosts.some((h) =>
      h.id === current.host_id && h.targets.some((t) => t.key === current.target))))
    return modal("Power management",
      note(current ? "The linked target is unavailable. Check the host configuration or unlink this computer." :
        "No approved targets are available. Connect an enabled host with an unassigned target."),
      unlink || btn("host", "Add host", "server", "primary"));
  // Never preselect an arbitrary machine when multiple hosts or targets match.
  const choices = (items, prompt) => items.length > 1 ? [["", prompt], ...items] : items;
  form("Power management",
    row("monitor", a.name, platforms[a.platform], computerStatus(a), "blue") +
    select("host_id", "Host agent", choices(hosts.map((h) => [h.id, joined([h.name, hostStatus(h)])]), "Choose a host"), current?.host_id) +
    '<div id="power-target"></div><div id="power-options"></div>' +
    (unlink ? '<div class="buttons">' + unlink + "</div>" : ""),
    "Save settings", async (d) => {
      await api(`/agents/${a.id}/power`, {
        host_id: Number(d.host_id), target: d.target,
        auto_start: !!d.auto_start, auto_resume: !!d.auto_resume,
        idle_action: d.idle_action || "none", idle_minutes: Number(d.idle_minutes || 10),
        startup_timeout: Number(d.startup_timeout),
      });
      done("Power settings saved");
    });
  const host = dlg.querySelector("[name=host_id]");
  function targets() {
    const h = hosts.find((item) => item.id === Number(host.value));
    $("#power-options").replaceChildren();
    $("#power-target").replaceChildren();
    if (!h) return;
    $("#power-target").innerHTML = select("target", "Approved target",
      choices(h.targets.map((t) => [t.key, joined([t.key, powerProvider(t.provider), powerState(t.status)])]), "Choose a target"),
      current?.host_id === h.id ? current.target : "");
    const target = dlg.querySelector("[name=target]");
    function options() {
      const t = h.targets.find((item) => item.key === target.value);
      if (!t) return $("#power-options").replaceChildren();
      const saved = current?.host_id === h.id && current.target === t.key ? current : null;
      const supports = (action) => t.actions.includes(action);
      const idle = [["none", "Keep running"]];
      if (supports("suspend")) idle.push(["suspend", "Suspend"]);
      if (supports("shutdown")) idle.push(["shutdown", t.provider === "azure" ? "Deallocate" : t.provider === "aws" ? "Stop instance" : "Shut down"]);
      $("#power-options").innerHTML =
        (supports("resume") ? check("auto_resume", "Resume when a job is waiting", saved?.auto_resume ?? true) : "") +
        (supports("start") || supports("wake") ? check("auto_start",
          supports("wake") ? "Send Wake-on-LAN when a job is waiting" : "Start if powered off",
          saved?.auto_start ?? false) : "") +
        numericField("startup_timeout", "Wait for worker readiness (seconds)", 30, 3600, saved?.startup_timeout ?? 180) +
        (idle.length > 1 ? '<div class="power-fields">' +
          select("idle_action", "After the last job", idle, saved?.idle_action) +
          numericField("idle_minutes", "Idle time (minutes)", 1, 1440, saved?.idle_minutes ?? 10) + "</div>" +
          note("Use dedicated machines. Starting a cloud VM may incur charges. Idle actions can interrupt other users.") :
          note("This target does not support idle power actions."));
      const action = dlg.querySelector("[name=idle_action]");
      if (action) {
        const minutes = dlg.querySelector("[name=idle_minutes]");
        action.onchange = () => minutes.disabled = action.value === "none";
        action.onchange();
      }
    }
    target.onchange = options;
    options();
  }
  host.onchange = targets;
  targets();
}
function setting(action, symbol, label, detail) {
  return `<button type="button" class="agent-setting" data-action="${action}">${tile(symbol, "blue")}
    <span>${esc(label)}<small>${detail}</small></span>${icon("chevron-right")}</button>`;
}
function workerSettings(a) {
  const p = powerFor(a);
  const description = a.poll_mode === "managed" ? "Only apps approved in Relaydesk can be used." :
    a.poll_mode === "desktop" ? "The worker selects apps locally." : "Waiting for a worker report.";
  return `<div class="agent-access"><strong>Desktop mode</strong>
    <div class="between">${modeBadge(a.poll_mode)}${btn("mode:" + a.id, a.poll_mode ? "Change mode" : "Set up mode", "chevron-right")}</div>
    <small>${description}</small></div>
    <div class="agent-settings">${a.desktop_apps ? setting("desktopApps:" + a.id, "blocks", "Manage apps",
      a.approved_apps.length + (a.approved_apps.length === 1 ? " approved app" : " approved apps")) : ""}
    ${setting("power:" + a.id, "power", "Power management",
      p ? esc(nameOf("hosts", p.host_id) + " / " + p.target) : "Not configured")}</div>`;
}
function modeGuide(a) {
  const form = dlg.querySelector("form");
  const heading = dlg.querySelector("#modal-title");
  const title = heading.textContent;
  heading.textContent = a.poll_mode ? "Change desktop mode" : "Set up desktop mode";
  form.hidden = true;
  const guide = document.createElement("section");
  const target = a.poll_mode === "managed" ? "desktop" : "managed";
  guide.innerHTML = `<p>${esc(a.name)} · ${esc(platforms[a.platform])}</p>
    ${Object.keys(desktopModes).map(mode => `<label class="mode-choice">
      <input type="radio" name="mode" value="${mode}" ${mode === target ? "checked" : ""}>
      <span>${modeBadge(mode)} ${mode === a.poll_mode ? tag("Current", "green") : ""}
      <small>${mode === "managed" ? "Admins approve apps in Relaydesk. Each workflow uses a subset." :
        "The worker can use all supported apps detected at startup."}</small></span></label>`).join("")}
    <div class="mode-steps" aria-live="polite"></div><hr><button type="button">${icon("arrow-left")}Back to settings</button>`;
  function explain() {
    const mode = guide.querySelector(":checked").value;
    const desktop = mode === "desktop";
    guide.querySelector("[aria-live]").innerHTML = mode === a.poll_mode ?
      note("This is the last mode reported by the worker.") :
      `<h3>Set up on the computer</h3><ol>
      <li>Wait for active work to finish, then stop the agent.</li>
      <li>In Relaydesk Agent, select <strong>${desktopModes[mode][0]}</strong> under Desktop mode. Choose Verify and save, then Start agent.
      For a standalone CLI worker, restart with <code>${desktop ? "--desktop" : "--managed-apps"}</code> and the same server URL and token.</li>
      <li>Check the mode here after reconnecting.${desktop ? "" : " Approve apps under Manage apps."}</li></ol>` +
      note(desktop ? "Starting clears managed approvals. OpenAI receives full-screen screenshots. Use a dedicated session." :
        "The worker shares supported app paths with admins. OpenAI receives the selected window and launcher.");
  }
  guide.onchange = explain;
  guide.querySelector("button").onclick = () => {
    guide.remove();
    heading.textContent = title;
    form.hidden = false;
    form.querySelector('[data-action^="mode:"]').focus();
  };
  dlg.append(guide);
  explain();
  lucide.createIcons();
  guide.querySelector(":checked").focus();
}
function agentForm(agent) {
  form(
    agent ? "Edit computer" : "Add computer",
    '<div class="agent-fields">' + nameInput("Computer name", "Mac mini 01") +
      select(
        "platform",
        "Operating system",
        Object.entries(platforms),
        agent?.platform,
      ) + "</div>" +
      note(
        agent
          ? "Changing the operating system interrupts active work. The token stays valid for the selected platform."
          : "After registration, connect this computer with its one-time token. Choose a Computer Use skill when you create a workflow.",
      ) + (agent ? workerSettings(agent) : ""),
    agent ? "Save changes" : "Register computer",
    async (d) => {
      if (agent) {
        await api(`/agents/${agent.id}`, d, "PATCH");
        return done("Computer updated");
      }
      const a = await api("/agents", d);
      secret("Computer registered", "Agent token", a.token, pairing(a));
    },
    agent ? moreActions("Computer", agent,
      btn("rotate:" + agent.id, "Rotate token", "refresh-cw") +
      btn("switch:" + agent.id, agent.enabled ? "Disable" : "Enable", agent.enabled ? "ban" : "check")) : "",
  );
  if (agent) {
    dlg.querySelector("[name=name]").value = agent.name;
    const platform = dlg.querySelector("[name=platform]");
    platform.onchange = () => { dlg.querySelector(".note").hidden = platform.value === agent.platform; };
    platform.onchange();
  }
}
function deleteComputer(agent) {
  const flows = state.workflows.filter((f) => f.agent_ids.includes(agent.id));
  const affected = flows.filter((f) => f.agent_ids.length === 1);
  form(
    "Delete computer",
    note(
      `Delete ${agent.name} and revoke its token? Active work may be incomplete. Run history is kept.`,
    ) +
      (flows.length
        ? textBlock(
            "Remove from workflows: " + flows.map((f) => f.name).join(", "),
          )
        : "") +
      (affected.length
        ? note(
            "These workflows will pause until you assign a new computer and resume them. Queued runs will be cancelled: " +
              affected.map((f) => f.name).join(", "),
          )
        : ""),
    "Delete computer",
    async () => {
      await api(`/agents/${agent.id}`, {}, "DELETE");
      done("Computer deleted");
    },
  );
  dlg.querySelector('[type="submit"]').className = "delete-confirm";
}
function managedSummary(a) {
  if (!a.desktop_apps) return "";
  const status = !a.online ? "Offline" : ({
    ready: "Ready", locked: "Session locked", app_missing: "App missing",
  })[a.desktop_readiness] || "Check desktop permissions";
  return `<hr><h3>Managed desktop apps</h3>
    <p>List approved apps in each workflow. This worker skips workflows that use worker settings.</p>` +
    details([["Desktop", status], ["Approved apps", String(a.approved_apps.length)]]);
}

function localAppPath(input, platform) {
  let path = input.trim();
  if (/^file:\/\/(localhost)?\//i.test(path)) {
    if (/[?#]/.test(path)) return "";
    try {
      path = decodeURIComponent(path.replace(/^file:\/\/(localhost)?/i, ""));
    } catch {
      return "";
    }
  }
  if (/[\x00-\x1f\x7f]/.test(path)) return "";
  if (platform === "windows") {
    return path.replace(/^\/(?=[a-z]:\/)/i, "").replaceAll("/", "\\");
  }
  if (platform === "linux") return path;
  path = path.replace(/\/$/, "");
  return /^\/(System\/)?Applications\/[^/.][^/]*\.app$/.test(path) ? path : "";
}

function manualStatus(status) {
  return ({
    approved: "Approved", pending: "Waiting for Mac", unavailable: "Missing or unsupported",
  })[status] || "Check on save";
}

function refreshManualStatus() {
  const list = $("#manual-apps");
  if (!list) return;
  const reported = find("agents", Number(list.dataset.agent))?.manual_apps;
  for (const row of list.children) {
    const status = reported?.[row.dataset.path];
    if (status) row.querySelector("small").textContent = manualStatus(status);
  }
}

function bindManualApps(a, selected, catalog) {
  const list = $("#manual-apps");
  const input = $("#app-link");
  const error = $("#app-link-error");
  const renderList = () => {
    list.innerHTML = [...selected].map(path =>
      `<div class="app-entry" data-path="${esc(path)}">
        <span class="app-initial">${esc(appName(path)[0])}</span>
        <div><strong>${esc(appName(path))}</strong><code>${esc(path)}</code>
        <small>${a.approved_apps.includes(path) ? "Approved" : catalog.has(path) ? "Save to approve" : manualStatus(a.manual_apps?.[path])}</small></div>
        <button type="button" class="bare danger" aria-label="Remove ${esc(appName(path))}">${icon("trash-2")}</button>
      </div>`).join("");
    refreshManualStatus();
    lucide.createIcons();
  };
  const add = () => {
    const value = localAppPath(input.value, a.platform);
    const same = path => a.platform === "linux" ? path === value : path.toLowerCase() === value.toLowerCase();
    const path = a.desktop_apps.find(same) || value;
    if (!value) error.textContent = "Paste a local app path or file link.";
    else if ([...selected].some(same)) error.textContent = "This app has already been added.";
    else if (!catalog.has(path) && !a.manual_apps)
      error.textContent = "This worker has not reported that app. Check the installation path.";
    else if (!catalog.has(path) && [...selected].filter(p => !catalog.has(p)).length >= 32)
      error.textContent = "This Mac already has 32 custom apps.";
    else {
      selected.add(path);
      input.value = "";
      error.textContent = "";
      renderList();
    }
    input.focus();
  };
  $("#add-app-link").onclick = add;
  input.oninput = () => error.textContent = "";
  input.onkeydown = e => {
    if (e.key === "Enter") {
      e.preventDefault();
      add();
    }
  };
  list.onclick = e => {
    const button = e.target.closest("button");
    if (button) {
      selected.delete(button.closest("[data-path]").dataset.path);
      renderList();
    }
  };
  renderList();
}

function desktopApps(a) {
  if (!a.desktop_apps) return toast("Refresh the computer details.");
  const catalog = new Set(a.desktop_apps);
  const selected = new Set([...a.approved_apps, ...Object.keys(a.manual_apps || {})]);
  const example = {
    macos: "file:///Applications/Microsoft%20Excel.app",
    windows: "file:///C:/Windows/System32/notepad.exe",
    linux: "file:///usr/bin/evince",
  }[a.platform];
  form("Desktop apps · " + a.name,
    `<p>Add the apps this computer may use. Each workflow can use a subset.</p>
    <div class="manual-app-section">
      <label for="app-link">Local app URL</label>
      <div class="app-link-row"><input id="app-link" maxlength="3072" autocomplete="off" spellcheck="false"
        placeholder="${example}" aria-describedby="app-link-help app-link-error">
        <button type="button" id="add-app-link">${icon("plus")}Add app</button></div>
      <small id="app-link-help">${a.platform === "macos"
        ? "Paste a file:// link or copy the app’s path in Finder with ⌥⌘C."
        : "Paste a file:// link or the full installation path on this computer."}</small>
      <div id="app-link-error" role="status"></div>
      <div id="manual-apps" data-agent="${a.id}"></div></div>` +
    note("Desktop apps can access signed-in accounts and files. Only the selected window and app launcher are sent to OpenAI."),
    "Save app access", async () => {
      if ($("#app-link").value.trim()) throw new Error("Add the app or clear the URL before saving.");
      const result = await api("/agents/" + a.id + "/apps", {
        paths: [...selected].filter(path => catalog.has(path)),
        manual: [...selected].filter(path => !catalog.has(path)),
      }, "PUT");
      done(Object.values(result.manual_apps || {}).includes("pending")
        ? "Saved. The Mac will check the added apps." : "App access updated");
    },
  );
  bindManualApps(a, selected, catalog);
}

function agentDetail(a) {
  modal(
    "View computer",
    row("monitor", a.name, "Last seen " + fmt(a.last_seen), computerStatus(a), "blue") +
      details([["Platform", platforms[a.platform]], ["Desktop mode", desktopModes[a.poll_mode]?.[0] || "Not reported"]]) +
      (admin() ? managedSummary(a) + pairing(a, false) : ""),
  );
}
function skillList() {
  const usage = new Map();
  for (const { skill_id } of state.workflows)
    usage.set(skill_id, (usage.get(skill_id) || 0) + 1);
  let used = 0;
  const rows = state.skills
    .map((s) => {
      const count = usage.get(s.id) || 0;
      if (count) used++;
      const search = joined([s.name, s.description]).toLowerCase();
      return `<div role="row" class="flow-row" data-status="${count ? 1 : 2}" data-search="${esc(search)}">
        <div role="rowheader" class="flex">${tile("blocks", "gold")}<div><strong>${esc(s.name)}</strong>${s.description ? `<small>${esc(s.description)}</small>` : ""}</div></div>
        <div role="cell">${count}</div>
        <div role="cell">${retired(s) ? "Retired" : onOff(count, "In use", "Unused")}</div>
        <div role="cell" class="buttons">${itemActions("Skill", s, count)}</div></div>`;
    })
    .join("");
  return searchableList(
    ["In use", "Unused"],
    used,
    state.skills.length,
    ["Skill", "Workflows", "Status", "Actions"],
    rows,
  );
}
function itemActions(type, item, used = false) {
  const view = btn("view" + type + ":" + item.id, "View");
  if (!admin()) return view;
  const edit = type === "Skill" && retired(item) ? "" : btn("edit" + type + ":" + item.id, "Edit", "pencil");
  return view + edit + (used ? "" : deleteButton(type, item));
}
function deleteButton(type, item) {
  return `<button type="button" class="bare danger" data-action="delete${type}:${item.id}" aria-label="Delete ${esc(item.name)}" title="Delete ${type.toLowerCase()}">${icon("trash-2")}</button>`;
}

function skillForm(skill) {
  form(
    skill ? "Edit skill" : "Create skill",
    nameInput("Skill name", "Search public documentation") +
      `<label>Description (optional)<input name="description" maxlength="1024" placeholder="What does this skill do and when should it run?"></label>` +
      `<label>Instructions<textarea name="instructions" maxlength="4000" required placeholder="Describe the permitted task and the expected result."></textarea></label>` +
      note("Computer Use sends instructions, input and screenshots to OpenAI. Use a dedicated session for low-risk tasks. Never include secrets."),
    skill ? "Save changes" : "Create skill",
    async (d) => {
      if (skill) await api("/skills/" + skill.id, d, "PUT");
      else {
        await api("/skills", d);
        listFilters.skills = 0;
        const search = $(".skills-list #flow-search");
        if (search) search.value = "";
      }
      done(skill ? "Skill updated" : "Skill created", "skills");
    },
  );
  if (skill) {
    dlg.querySelector("[name=name]").value = skill.name;
    dlg.querySelector("[name=description]").value = skill.description || "";
    dlg.querySelector("[name=instructions]").value = skill.instructions;
  }
}
function flowForm(f) {
  const skills = state.skills.filter((s) => !retired(s));
  if (!skills.length || !state.agents.some((a) => a.enabled)) {
    const needComputer = !state.agents.some((a) => a.enabled);
    modal(
      "Set up your workspace",
      note("You need a skill and an enabled computer to create a workflow."),
      needComputer
        ? btn("agent", "Add computer", "plus", "primary")
        : btn("skill", "Create skill", "plus", "primary"),
    );
    return;
  }
  const apps = Object.fromEntries(Object.keys(pathExamples).map(os =>
    [os, [...(f?.app_paths?.[os] ?? [])]],
  ));
  const body =
    '<div class="flow-layout"><div>' +
    nameInput("Workflow name", "Research public documentation") +
    select(
      "skill_id",
      "Skill",
      skills.map((s) => [s.id, s.name]),
      f?.skill_id,
    ) +
    `<fieldset><legend>Computer pool</legend><p id="targetHelp"></p><div id="pool"></div></fieldset>
 <label>Timeout in seconds<input name="timeout" type="number" min="30" max="1800" value="${f?.timeout ?? 180}" required></label>` +
    check(
      "require_approval",
      "Request admin approval of the result",
      f?.require_approval,
    ) +
    note(
      reviewHelp +
        (f
          ? " Existing triggers stay connected."
          : " Add triggers after creating the workflow."),
    ) + `</div>
    <fieldset id="app-policy">
      <legend>${icon("shield-check")} App access</legend>
      ${select("access", "Permission level", [
        ["paths", "Only listed desktop apps"],
        ["local", "Use worker settings"],
      ], f && !f.app_paths ? "local" : "paths")}
      <div id="allowed-apps">
        <p>Each computer must also allow these apps locally. Only the selected window is captured.</p>
        <div id="app-groups"></div>
      </div>
      <p id="local-access">Standalone workers can use all locally approved apps and may share the full screen. Managed workers skip these jobs.</p>
    </fieldset></div>`;
  form(
    f ? "Edit workflow" : "New workflow",
    body,
    f ? "Save changes" : "Create workflow",
    async (d, fields) => {
      const agent_ids = fields.getAll("agent").map(Number);
      if (!agent_ids.length) throw new Error("Select at least one computer.");
      const app_paths = d.access === "paths" ? {} : null;
      if (app_paths) {
        for (const os of selectedPlatforms()) {
          if (!apps[os].length) {
            dlg.querySelector(`[data-os="${os}"] [data-add]`).focus();
            throw new Error(`Add at least one app for ${platforms[os]}.`);
          }
          app_paths[os] = apps[os];
        }
      }
      const w = await api(
        f ? "/workflows/" + f.id : "/workflows",
        {
          name: d.name,
          skill_id: Number(d.skill_id),
          agent_ids,
          app_paths,
          require_approval: !!d.require_approval,
          timeout: Number(d.timeout),
        },
        f ? "PUT" : "POST",
      );
      done(f ? "Workflow updated" : "Workflow created", "workflows/" + w.id);
    },
  );
  if (f) dlg.querySelector("[name=name]").value = f.name;
  const agents = state.agents.filter((a) => a.enabled);
  $("#pool").innerHTML = agents.map((a) =>
    `<label class="check"><input type="checkbox" name="agent" value="${a.id}" ${(f ? f.agent_ids.includes(a.id) : agents.length === 1) ? "checked" : ""}><span>${esc(a.name)}<small>${esc(joined([platforms[a.platform], online(a)]))}</small></span></label>`
  ).join("");
  const access = dlg.querySelector("[name=access]");
  const selectedPlatforms = () => new Set(Array.from(
    dlg.querySelectorAll("[name=agent]:checked"),
    el => find("agents", Number(el.value)).platform,
  ));
  const groups = $("#app-groups");
  const refresh = () => {
    dlg.querySelector("form > [role=alert]").textContent = "";
    const selected = Array.from(dlg.querySelectorAll("[name=agent]:checked"),
      el => find("agents", Number(el.value)));
    groups.innerHTML = [...selectedPlatforms()].map(os => {
      const workers = selected.filter(a => a.platform === os && a.desktop_apps);
      const group = appGroup(os, apps[os], true);
      if (!workers.length) return group;
      const allowed = workers.filter(a => apps[os].every(path => a.approved_apps.includes(path)));
      const choices = [...new Set(allowed.flatMap(a => a.approved_apps))]
        .filter(path => !apps[os].includes(path));
      const hint = !allowed.length || !allowed.some(a => a.approved_apps.length)
        ? "No matching approvals on managed computers. Check Computers → Manage apps."
        : !allowed.some(a => a.online && a.desktop_readiness === "ready")
          ? "Managed desktops are offline, locked or missing permissions." : "";
      return group + `<div class="approved-choices" data-os="${os}">
        ${hint ? note(hint) : ""}
        ${choices.length && apps[os].length < 6 ? `<small>Approved on a selected computer</small>
          <div class="flex">${choices.map(path =>
            `<button type="button" data-pick="${esc(path)}" title="${esc(path)}">${icon("plus")}${esc(appName(path))}</button>`
          ).join("")}</div>` : ""}</div>`;
    }).join("")
      || "<small>Select a computer to add apps.</small>";
    lucide.createIcons();
  };
  groups.onclick = (event) => {
    const button = event.target.closest("button");
    if (!button) return;
    const os = button.closest("[data-os]").dataset.os;
    if (button.dataset.pick) {
      apps[os].push(button.dataset.pick);
      return refresh();
    }
    const { edit, remove, add } = button.dataset;
    appDialog(os, apps[os], add === undefined ? Number(edit ?? remove) : undefined, remove !== undefined, refresh);
  };
  const update = () => {
    const restricted = access.value === "paths";
    $("#allowed-apps").hidden = !restricted;
    $("#local-access").hidden = restricted;
    refresh();
    $("#targetHelp").textContent = "Select computers with access to the apps described in the skill. One computer runs each job.";
  };
  $("#pool").onchange = access.onchange = update;
  update();
}
function launchForm(f) {
  if (!state.openai_configured) {
    return modal(
      "OpenAI key required",
      note(
        "Ask an administrator to add an API key in Settings → OpenAI.",
      ),
    );
  }
  const computers = f.agent_ids.map((k) => nameOf("agents", k)).join(", ");
  const caution = "This job can perform actions in a live session. OpenAI will receive screenshots and input. Do not provide secrets.";
  form(
    "Run workflow",
    `<h3>${esc(f.name)}</h3><small>${esc(joined([nameOf("skills", f.skill_id), computers]))}</small>
 <label>Input<textarea name="input" required maxlength="2000"></textarea></label>` +
      note(caution + " All workspace users can see the input and result."),
    "Start run",
    async (d) => {
      const run = await api(`/workflows/${f.id}/run`, d).catch((e) => {
        if (e.name === "TimeoutError" || e.name === "TypeError")
          throw new Error(
            "No response received. Check Runs before retrying to avoid duplicate jobs.",
          );
        throw e;
      });
      done(`Run #${run.id} submitted`, "runs/" + run.id);
    },
  );
  dlg.querySelector("textarea").focus();
}
function lookupForm() {
  form(
    "Find a run",
    `<label>Run ID<input name="key" type="number" min="1" required></label>`,
    "Open run",
    async (d) => {
      const r = await api(`/runs/${Number(d.key)}`);
      outsideRun = r;
      closeModal();
      location.hash = "runs/" + r.id;
      render();
    },
  );
}
function triggerInput(value = "") {
  return `<label class="trigger-input">Workflow input<textarea name="input" required maxlength="2000">${esc(value)}</textarea></label>`;
}
function triggerNotice() {
  return note(
    "Each run sends input and screenshots to OpenAI and can incur charges." +
      " All workspace users can see inputs and results.",
  );
}
function scheduleForm(f) {
  const current = f.schedule;
  const presets = [
    ["0 9 * * 1-5", "Weekdays at 09:00"],
    ["0 9 * * *", "Daily at 09:00"],
    ["0 9 * * 1", "Mondays at 09:00"],
    ["0 * * * *", "Every hour"],
    ["custom", "Custom cron"],
  ];
  const cron = current?.cron || presets[0][0];
  const zone =
    current?.timezone ||
    Intl.DateTimeFormat().resolvedOptions().timeZone ||
    "UTC";
  const zones = [
    "UTC",
    ...(Intl.supportedValuesOf?.("timeZone") || [
      "Europe/Berlin",
      "America/New_York",
    ]),
  ];
  form(
    current ? "Edit schedule" : "Add schedule",
    `<p>${esc(f.name)}</p>` +
      select(
        "preset",
        "Repeat",
        presets,
        presets.some(([v]) => v === cron) ? cron : "custom",
      ) +
      `<label>Cron expression<input name="cron" spellcheck="false" maxlength="100" required value="${esc(cron)}"></label>
      <small>Minute, hour, day of month, month, day of week</small>
      <label>Time zone<input name="timezone" list="timezones" required maxlength="80" spellcheck="false" value="${esc(zone)}"></label>
      <datalist id="timezones">${zones.map((z) => `<option value="${esc(z)}"></option>`).join("")}</datalist>` +
      triggerInput(current?.input) +
      triggerNotice(),
    "Save schedule",
    async (d) => {
      if (!d.input.trim())
        throw new Error("Provide an input for each scheduled run.");
      const cron = d.cron.trim().replace(/\s+/g, " ");
      if (cron.split(" ").length !== 5)
        throw new Error("Use a five-field cron expression.");
      await api(`/workflows/${f.id}/schedule`, {
        enabled: true,
        cron,
        timezone: d.timezone.trim(),
        input: d.input.trim(),
      });
      done("Schedule saved");
    },
  );
  const preset = dlg.querySelector("[name=preset]");
  const expression = dlg.querySelector("[name=cron]");
  preset.onchange = () => {
    if (preset.value === "custom") expression.focus();
    else expression.value = preset.value;
  };
  expression.oninput = () => {
    preset.value =
      presets.find(([v]) => v === expression.value)?.[0] || "custom";
  };
}
function emailForm(f) {
  const rule = f.email;
  form(
    rule ? "Edit email rule" : "Add email rule",
    `<p>${esc(f.name)}</p>` +
      select(
        "mailbox",
        "Mailbox",
        [
          ["", "Choose a mailbox"],
          ...readyBoxes().map((m) => [m.id, m.label + " · " + providerName(m)]),
        ],
        rule?.mailbox || (readyBoxes().length === 1 ? readyBoxes()[0].id : ""),
      ) +
      `
    <label>Sender address<input name="sender" type="email" placeholder="reports@example.org" required maxlength="254" value="${esc(rule?.sender)}"></label>
    <small>Use one exact address. Sender matching alone cannot verify identity.</small>
    <label>Subject contains (optional)<input name="subject" maxlength="180" placeholder="Any subject" value="${esc(rule?.subject)}"></label>` +
      select(
        "input_mode",
        "Run input",
        [
          ["fixed", "Use a fixed value"],
          ["subject", "Use the email subject"],
        ],
        rule?.input_mode,
      ) +
      triggerInput(rule?.input) +
      '<p id="subject-warning">Treat the subject as untrusted input. Avoid messages containing sensitive information.</p>' +
      triggerNotice(),
    "Save email rule",
    async (d) => {
      const input = d.input_mode === "fixed" ? d.input.trim() : "";
      if (d.input_mode === "fixed" && !input)
        throw new Error("Provide a fixed input for matching emails.");
      await api(`/workflows/${f.id}/email`, {
        enabled: true,
        mailbox: d.mailbox,
        sender: d.sender.trim(),
        subject: d.subject.trim(),
        input_mode: d.input_mode,
        input,
      });
      done("Email rule saved");
    },
  );
  const mode = dlg.querySelector("[name=input_mode]");
  mode.onchange = () => {
    const fixed = mode.value === "fixed";
    $(".trigger-input").hidden = !fixed;
    $(".trigger-input textarea").disabled = !fixed;
    $("#subject-warning").hidden = fixed;
  };
  mode.onchange();
}
function removeTrigger(f, kind) {
  const label = kind === "schedule" ? "schedule" : "email rule";
  form(
    "Remove " + label + "?",
    `<p>New runs will no longer start from this ${label} for ${esc(f.name)}.</p>`,
    "Remove " + label,
    async () => {
      await api(`/workflows/${f.id}/${kind}`, { enabled: false });
      done(kind === "schedule" ? "Schedule removed" : "Email rule removed");
    },
  );
}
function updateHook(f, action) {
  const enabled = action !== "hookoff";
  const title =
    action === "hookon"
      ? "Enable webhook"
      : enabled
        ? "Rotate secret"
        : "Disable webhook";
  const endpoint = `${location.origin}/api/hooks/${f.id}`;
  form(
    title,
    `<p>${esc(f.name)}</p>${textBlock(endpoint)}` +
      note(
        enabled
          ? "Anyone with this signing secret can submit jobs to this workflow. Enabling it replaces any existing secret."
          : "Existing clients will no longer be able to submit jobs with their signing secret.",
      ),
    title,
    async () => {
      const res = await api(`/workflows/${f.id}/webhook`, { enabled });
      if (enabled)
        secret(
          "Webhook enabled",
          "Signing secret",
          res.secret,
          `<hr><h3>POST endpoint</h3>${textBlock(endpoint)}<p>Sign the request with this secret. See scripts/trigger.py for a working example.</p>`,
        );
      else done("Webhook disabled");
    },
  );
}
function action(a, k) {
  switch (a) {
    case "close":
      return closeModal();
    case "onlyAI":
      if (eventView.run) {
        eventView.ai = !eventView.ai;
        paintEvents();
        return;
      }
      const prefix = $("#filters").elements.namedItem("action");
      prefix.value = prefix.value === "openai." ? "" : "openai.";
      return $("#filters").requestSubmit();
    case "clearEvents":
      $("#filters").reset();
      $("#filters").elements.q.focus();
      $("#filters").elements.until.setCustomValidity("");
      return $("#filters").requestSubmit();
    case "older":
      eventView.params.set("before", eventView.rows.at(-1).id);
      return loadEvents(eventView);
    case "newest":
      eventView.params.delete("before");
      return loadEvents(eventView);
    case "refresh":
      return sync(true);
    case "logout":
      return api("/logout", {}).then(() => {
        location.hash = "";
        signIn();
      });
    case "copy":
      return copySecret();
    case "user":
      return userForm();
    case "edit":
      return userForm(find("users", k));
    case "openai":
      if (admin()) return openaiForm();
      return;
    case "password":
      return passwordForm();
    case "skill":
      return skillForm();
    case "editSkill":
      return skillForm(find("skills", k));
    case "deleteSkill": {
      const s = find("skills", k);
      return form(
        "Delete skill",
        note(
          `Delete “${s.name}” and its SKILL.md file? This cannot be undone.`,
        ),
        "Delete skill",
        async () => {
          await api("/skills/" + k, {}, "DELETE");
          done("Skill deleted", "skills");
        },
      );
    }
    case "viewSkill": {
      const s = find("skills", k);
      return modal(
        s.name,
        `<p>${esc(s.description || "")}</p>${textBlock(s.instructions)}`,
      );
    }
    case "host":
      return hostForm();
    case "hostSetup":
      return hostSetup();
    case "viewHost":
    case "editHost":
      return hostForm(find("hosts", k), a === "viewHost");
    case "deleteHost": {
      const h = find("hosts", k);
      form("Delete host", note(`Delete “${h.name}” and revoke its token? This cannot be undone.`),
        "Delete host", async () => {
          await api("/hosts/" + k, {}, "DELETE");
          done("Host deleted");
        });
      dlg.querySelector('[type="submit"]').className = "delete-confirm";
      return;
    }
    case "enableHost":
    case "rotateHost":
      return changeHost(find("hosts", k), a === "rotateHost");
    case "power":
      return powerForm(find("agents", k));
    case "unlink":
      return form("Unlink target", note("Stop managing power for " + nameOf("agents", k) + "? The worker stays registered."), "Unlink target", async () => {
        await api(`/agents/${k}/power`, {host_id: null});
        done("Target unlinked");
      });
    case "agent":
      return agentForm();
    case "mode":
      return modeGuide(find("agents", k));
    case "editComputer":
      return agentForm(find("agents", k));
    case "deleteComputer":
      return deleteComputer(find("agents", k));
    case "desktopApps":
      return desktopApps(find("agents", k));
    case "viewComputer":
      return agentDetail(find("agents", k));
    case "rotate": {
      const agent = find("agents", k);
      return form(
        "Rotate token",
        note(
          "The existing token for " +
            agent.name +
            " will stop working. This may interrupt an active run.",
        ),
        "Rotate token",
        async () => {
          const r = await api(`/agents/${k}/rotate`, {});
          secret("Token rotated", "New agent token", r.token, pairing(agent));
        },
      );
    }
    case "switch": {
      const agent = find("agents", k);
      const title = agent.enabled ? "Disable computer" : "Enable computer";
      return form(
        title,
        note(
          agent.name +
            (agent.enabled
              ? " will lose access. Check any active runs for partial changes."
              : " can connect and claim jobs again."),
        ),
        title,
        async () => {
          await api(`/agents/${k}`, { enabled: !agent.enabled }, "PATCH");
          done("Computer updated");
        },
      );
    }
    case "filter":
      listFilters[page] = k;
      return render();
    case "manageApps":
      flowForm(find("workflows", k));
      return dlg.querySelector("[name=access]").focus();
    case "editFlow":
      return flowForm(find("workflows", k));
    case "deleteFlow": {
      const f = find("workflows", k);
      form(
        "Delete “" + f.name + "”?",
        note(
          "This permanently removes the workflow and all its triggers. Past runs and audit records stay available.",
        ) + textBlock(triggerSummary(f)),
        "Delete workflow",
        async () => {
          await api("/workflows/" + k, {}, "DELETE");
          done("Workflow deleted", "workflows");
        },
      );
      dlg.querySelector('[type="submit"]').className = "delete-confirm";
      return;
    }
    case "flow":
      return flowForm();
    case "schedule":
      return scheduleForm(find("workflows", k));
    case "email":
      return emailForm(find("workflows", k));
    case "removeschedule":
    case "removeemail":
      return removeTrigger(find("workflows", k), a.slice(6));
    case "hookon":
    case "hookoff":
    case "rotatehook":
      return updateHook(find("workflows", k), a);
    case "toggle": {
      const f = find("workflows", k);
      const title = f.enabled ? "Pause workflow" : "Resume workflow";
      return form(
        title,
        note(
          f.name +
            (f.enabled
              ? " will stop accepting new submissions and cancel queued jobs. Running jobs can still finish."
              : " will accept new submissions."),
        ),
        title,
        async () => {
          await api(`/workflows/${k}`, { enabled: !f.enabled }, "PATCH");
          done("Workflow updated");
        },
      );
    }
    case "panel":
      step = k;
      render();
      if (innerWidth < 676) $(".panel").scrollIntoView();
      return;
    case "launch":
      return launchForm(find("workflows", k));
    case "lookup":
      return lookupForm();
    case "approve":
    case "reject":
    case "cancel": {
      const cancel = a === "cancel";
      const title = cancel
        ? "Cancel run"
        : a === "approve"
          ? "Approve result"
          : "Reject result";
      return form(
        title,
        `<p>Run #${k}</p>` +
          note(
            cancel
              ? "The worker may have already performed some steps. Verify any partial changes on the target system."
              : reviewHelp,
          ),
        title,
        async () => {
          await api(
            `/runs/${k}/` + (cancel ? "cancel" : "review"),
            cancel ? {} : { approve: a === "approve" },
          );
          done(cancel ? "Cancellation requested" : "Decision recorded");
        },
      );
    }
  }
}
async function copySecret() {
  const input = $("dialog .secret"),
    msg = $("#copied");
  input.select();
  try {
    await navigator.clipboard.writeText(input.value);
    msg.textContent = "Copied.";
  } catch {
    msg.textContent = "Use your keyboard to copy the selection.";
  }
}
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
  if (!state) return;
  if (!dlg.querySelector('[aria-busy="true"]') && !dlg.querySelector(".secret"))
    closeModal();
  step = 0;
  resetEvents();
  render();
  window.scrollTo(0, 0);
  if (page === "runs" && id && !find("runs", id)) void fetchOutside(id, syncId);
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && me) void sync();
});
setInterval(() => {
  if (me && !document.hidden) void sync();
}, 5000);
void sync();
