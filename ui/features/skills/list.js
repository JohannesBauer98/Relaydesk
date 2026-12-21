import { session } from "../../core/state.js";
import { joined, onOff } from "../../components/list.js";
import { esc, tile } from "../../components/markup.js";
import { retired } from "../../core/selectors.js";
import { itemActions } from "../../components/menu.js";
import { searchableList } from "../../components/search.js";

function skillList() {
  const usage = new Map();
  for (const { skill_id } of session.state.workflows)
    usage.set(skill_id, (usage.get(skill_id) || 0) + 1);
  let used = 0;
  const rows = session.state.skills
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
    session.state.skills.length,
    ["Skill", "Workflows", "Status", "Actions"],
    rows,
  );
}

export { skillList };
