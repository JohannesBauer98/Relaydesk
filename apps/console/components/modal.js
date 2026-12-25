import { $, dlg } from "./dom.js";
import { btn, esc, primary } from "./markup.js";

let toastTimer;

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

export { bindForm, closeModal, form, modal, toast };
