import { btn, esc, icon } from "./markup.js";
import { admin } from "../core/permissions.js";
import { retired } from "../core/selectors.js";

function moreActions(type, item, controls, canDelete = true) {
  return `<details class="more-actions"><summary aria-label="More actions">${icon("ellipsis")}<span>More actions</span></summary>
    <div>${btn("view" + type + ":" + item.id, "View details", "info")}${controls}
    ${canDelete ? btn("delete" + type + ":" + item.id, "Delete", "trash-2", "danger") : ""}</div></details>`;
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

export { itemActions, moreActions };
