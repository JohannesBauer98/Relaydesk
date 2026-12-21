import { view } from "../core/state.js";
import { pages } from "../core/navigation.js";
import { $ } from "./dom.js";

const listFilters = { workflows: 0, skills: 0 };
function searchableList(labels, active, total, columns, rows) {
  const counts = [total, active, total - active];
  const tabs = ["All", ...labels]
    .map((label, index) =>
      `<button data-action="filter:${index}" aria-pressed="${index === listFilters[view.page]}">${label} ${counts[index]}</button>`,
    )
    .join("");
  return `<section class="flow-list ${view.page}-list"><div class="between"><div class="flow-tabs">${tabs}</div>
    <input id="flow-search" data-page="${view.page}" type="search" aria-label="Search ${view.page}" placeholder="Search ${view.page}"></div>
    <div class="flow-table">
      <div role="table" aria-label="${pages[view.page][0]}">
        <div role="row" class="flow-row flow-head">${columns.map((label) => `<span role="columnheader">${label}</span>`).join("")}</div>
        ${rows}
      </div>
      <p id="no-flows" role="status" hidden>No matching ${view.page}</p>
    </div></section>`;
}
function filterList() {
  const query = $("#flow-search").value.toLowerCase().trim();
  let visible = 0;
  for (const row of document.querySelectorAll(".flow-row[data-status]")) {
    row.hidden =
      (listFilters[view.page] !== 0 && Number(row.dataset.status) !== listFilters[view.page]) ||
      !row.dataset.search.includes(query);
    if (!row.hidden) visible++;
  }
  $("#no-flows").hidden = visible > 0;
}

export { filterList, listFilters, searchableList };
