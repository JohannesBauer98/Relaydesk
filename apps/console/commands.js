import { closeModal, toast } from "./components/modal.js";

function done(message, route) {
  closeModal();
  toast(message);
  if (route && location.hash !== "#" + route) location.hash = route;
  window.dispatchEvent(new Event("relaydesk:refresh"));
}

export { done };
