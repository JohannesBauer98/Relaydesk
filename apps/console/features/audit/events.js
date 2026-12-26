import { session, view } from "../../core/state.js";
import { btn, esc, icon, link, note, textBlock } from "../../components/markup.js";
import { statusName, statusTag } from "../../components/status.js";
import { $ } from "../../components/dom.js";
import { api, endpoint } from "../../core/api.js";
import { formatCost, requestCost, runCost } from "./cost.js";
import { fmt } from "../../core/selectors.js";
import { details, joined } from "../../components/list.js";

let eventView = null;
function resetEvents() {
  clearTimeout(eventView?.timer);
  eventView = null;
}
function eventPanel(run, onRows = null) {
  const key = run ? "run/" + run.id + "/" + run.status : location.hash;
  if (eventView?.key !== key) {
    const params = new URLSearchParams();
    const rid = location.hash.match(/^#audit\/(\d+)$/)?.[1];
    if (!run && rid) params.set("run_id", rid);
    eventView = { key, run: run?.id, params };
    void loadEvents(eventView);
  }
  eventView.onRows = onRows;
  const history = '<div id="history" aria-live="polite"></div>';
  if (run) return `<article class="events"><h2>${onRows ? "Event log" : "Timeline"}</h2>${history}</article>`;
  const actors = new Set([
    "system",
    ...session.state.users.map((u) => u.username),
    ...session.state.agents.map((a) => "agent:" + a.id),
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
  const heading = view.page === "audit"
    ? `<b>${esc(label)}</b><span>${e.outcome ? statusTag(e.outcome) : "—"}</span>
       <span>${esc(e.actor)}</span><span>${e.run_id ? "#" + esc(e.run_id) : "—"}</span>
       <time>${fmt(e.created_at)}</time>${icon("chevron-right")}`
    : `<b>${esc(label)}</b> ${e.outcome ? statusTag(e.outcome) : ""}
 <small>${esc(joined(["#" + e.id, fmt(e.created_at), e.actor, e.run_id ? "Run #" + e.run_id : e.target]))}</small>
 ${summary.length ? "<span>" + esc(joined(summary)) + "</span>" : ""}`;
  return `<details data-event="${e.id}"><summary>${heading}</summary>
 ${details([
   ...(view.page === "audit" ? [["Event ID", e.id]] : []),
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
 ${view.page === "audit" && e.run_id ? link("runs/" + e.run_id, "Open run #" + e.run_id) : ""}</details>`;
}
function paintEvents() {
  const el = $("#history"),
    v = eventView;
  if (!el || !v) return;
  const cost = v.run && $("#run-cost");
  v.onRows?.(v.error ? [] : v.rows || []);
  if (cost) cost.textContent = "—";
  if (!v.run) {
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
  if (cost) cost.textContent = formatCost(runCost(ai, requests));
  const controls = btn("onlyAI", v.ai ? "All events" : "OpenAI requests");
  if (!v.run && rows.length) {
    const params = new URLSearchParams(v.applied);
    params.set("before", String(rows[0].id + 1));
    $("#audit-export div").innerHTML = ["csv", "json"]
      .map(
        (f) =>
          `<a class="button" download href="${endpoint("/audit")}?${esc(params.toString())}&amp;export=${f}">${f.toUpperCase()}</a>`,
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
}

export { bindEvents, eventPanel, eventView, loadEvents, paintEvents, resetEvents };
