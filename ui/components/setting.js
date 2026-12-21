import { esc, icon, tile } from "./markup.js";

function setting(action, symbol, label, detail) {
  return `<button type="button" class="agent-setting" data-action="${action}">${tile(symbol, "blue")}
    <span>${esc(label)}<small>${detail}</small></span>${icon("chevron-right")}</button>`;
}

export { setting };
