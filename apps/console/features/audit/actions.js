import { eventView, loadEvents, paintEvents } from "./events.js";
import { $ } from "../../components/dom.js";

export const auditActions = {
  onlyAI() {
    if (eventView.run) {
      eventView.ai = !eventView.ai;
      paintEvents();
      return;
    }
    const prefix = $("#filters").elements.namedItem("action");
    prefix.value = prefix.value === "openai." ? "" : "openai.";
    return $("#filters").requestSubmit();
  },
  clearEvents() {
    $("#filters").reset();
    $("#filters").elements.q.focus();
    $("#filters").elements.until.setCustomValidity("");
    return $("#filters").requestSubmit();
  },
  older() {
    eventView.params.set("before", eventView.rows.at(-1).id);
    return loadEvents(eventView);
  },
  newest() {
    eventView.params.delete("before");
    return loadEvents(eventView);
  },
};
