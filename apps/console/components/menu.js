import { btn, icon } from "./markup.js";

function moreActions(type, item, controls, canDelete = true) {
  return `<details class="more-actions"><summary aria-label="More actions">${icon("ellipsis")}<span>More actions</span></summary>
    <div>${btn("view" + type + ":" + item.id, "View details", "info")}${controls}
    ${canDelete ? btn("delete" + type + ":" + item.id, "Delete", "trash-2", "danger") : ""}</div></details>`;
}

export { moreActions };
