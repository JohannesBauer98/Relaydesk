import { closeModal, form } from "../../components/modal.js";
import { api } from "../../core/api.js";
import { view } from "../../core/state.js";

function lookupForm() {
  form(
    "Find a run",
    `<label>Run ID<input name="key" type="number" min="1" required></label>`,
    "Open run",
    async (d) => {
      const r = await api(`/runs/${Number(d.key)}`);
      view.outsideRun = r;
      closeModal();
      location.hash = "runs/" + r.id;
    },
  );
}

export { lookupForm };
