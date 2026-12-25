import { esc, icon, note } from "../../components/markup.js";
import { statusColors, statusName, statusTag } from "../../components/status.js";
import { view } from "../../core/state.js";
import { fmt } from "../../core/selectors.js";
import { $ } from "../../components/dom.js";
import { api } from "../../core/api.js";

const runSources = {manual:"mouse-pointer-2", schedule:"calendar-clock", webhook:"webhook", email:"mail", service:"server"};
const runColumns = {id:"Run ID", workflow:"Workflow", status:"Status", source:"Source", computer:"Computer", started:"Started"};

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
  const {page, size, sort, direction} = view.runFilters;
  const offset = (page - 1) * size;
  const headers = Object.entries(runColumns).map(([key,title]) => {
    const active = sort === key;
    const arrow = direction === "asc" ? "arrow-up" : "arrow-down";
    return `<th ${active ? 'aria-sort="' + direction + 'ending"' : ""}>
      <button data-sort="${key}">${title}${active ? icon(arrow) : ""}</button></th>`;
  });
  const body = rows.map(r => `<tr>
    <td>#${r.id}</td><td>${esc(r.workflow)}${r.workflow_version ? " · v" + r.workflow_version : ""}</td><td>${statusTag(r.status)}</td>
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
  const filters = view.runFilters, results = $("#run-results");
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

export { bindRunTable, runTable };
