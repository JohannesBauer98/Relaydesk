import { modal } from "./modal.js";
import { btn, esc } from "./markup.js";
import { $ } from "./dom.js";

export function secretField(label, value) {
  return `<p>This is the only time this value is shown. Store it securely before closing.</p><label>${esc(label)}<input class="secret" readonly autocomplete="off" spellcheck="false" value="${esc(value)}"></label><div class="flex">${btn("copy", "Copy", "copy")}<small id="copied" role="status"></small></div>`;
}

function secret(title, label, value, body) {
  modal(
    title,
    secretField(label, value) + body,
    btn("close", "Done", "check", "primary"),
  );
  window.dispatchEvent(new Event("relaydesk:refresh"));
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

export { copySecret, secret };
